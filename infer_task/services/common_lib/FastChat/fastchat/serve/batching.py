import time
import asyncio
import concurrent.futures
import logging
from functools import wraps
from dataclasses import dataclass
from inspect import iscoroutinefunction, isasyncgenfunction
from typing import (
    Any,
    Callable,
    Dict,
    List,
    Optional,
    overload,
    Tuple,
    Type,
    TypeVar,
    AsyncGenerator,
    Iterable,
)

from ray.util.metrics import Gauge
from ray.util.annotations import PublicAPI
from ray.serve.exceptions import RayServeException
from ray._private.utils import get_or_create_event_loop
from ray.serve._private.utils import extract_self_if_method_call
from ray._private.signature import extract_signature, flatten_args, recover_args
from fastchat.serve.triton_worker_util import (
    RequestData,
)
from pylib.fastapi import SystemOverloadException
import ray.util.queue


@dataclass
class _SingleRequest:
    # self_arg: Any
    request_data: RequestData
    future: asyncio.Future


@dataclass
class _GeneratorResult:
    result: Any
    next_future: asyncio.Future


class _BatchQueue2:
    def __init__(
        self,
        max_batch_size: int,
        batch_wait_timeout_s: float,
        batch_request_timeout_s: float,
        handle_batch_func: Optional[Callable] = None,
    ) -> None:
        """Async queue that accepts individual items and returns batches.

        Respects max_batch_size and timeout_s; a batch will be returned when
        max_batch_size elements are available or the timeout has passed since
        the previous get.

        If handle_batch_func is passed in, a background coroutine will run to
        poll from the queue and call handle_batch_func on the results.

        Cannot be pickled.

        Arguments:
            max_batch_size: max number of elements to return in a batch.
            timeout_s: time to wait before returning an incomplete
                batch.
            handle_batch_func(Optional[Callable]): callback to run in the
                background to handle batches if provided.
        """
        logging.info(
            f"kkkkk - _BatchQueue:init(), handle_batch_func: {handle_batch_func}"
        )
        self.queue: asyncio.Queue[_SingleRequest] = asyncio.Queue()
        self.max_batch_size = max_batch_size
        self.batch_wait_timeout_s = batch_wait_timeout_s
        self.batch_request_timeout_s = batch_request_timeout_s
        self.queue_put_event = asyncio.Event()

        self._handle_batch_task = None
        if handle_batch_func is not None:
            logging.info(
                "kkkkk-1 [_BatchQueue:init()] create_task, _process_batches(handle_batch_func)"
            )
            self._handle_batch_task = get_or_create_event_loop().create_task(
                self._process_batches(handle_batch_func)
            )
        self._metrics_triton_batcher_pending_queue_size = Gauge(
            "triton_infer_batcher_pending_queue_size",
        )
        self._metrics_triton_batcher_waited_batch_time = Gauge(
            "triton_infer_batcher_waited_batch_time",
        )
        self._metrics_triton_batcher_batched_items = Gauge(
            "triton_infer_batcher_batched_items",
        )
        self._metrics_triton_batcher_concurrency_tasks = Gauge(
            "triton_infer_batcher_concurrency_tasks",
        )
        self._metrics_triton_batcher_batch_counter = Gauge(
            "triton_infer_batcher_batch_counter",
        )

    def put(self, request: Tuple[_SingleRequest, asyncio.Future]) -> None:
        self.queue.put_nowait(request)
        self.queue_put_event.set()

    async def wait_for_batch(self) -> List[Any]:
        """Wait for batch respecting self.max_batch_size and self.timeout_s.

        Returns a batch of up to self.max_batch_size items. Waits for up to
        to self.timeout_s after receiving the first request that will be in
        the next batch. After the timeout, returns as many items as are ready.

        Always returns a batch with at least one item - will block
        indefinitely until an item comes in.
        """

        logging.info(f"dddddd - [wait_for_batch()] - start")

        batch = []
        # will block if there is no request in queue
        batch.append(await self.queue.get())

        # Cache current max_batch_size and batch_wait_timeout_s for this batch.
        max_batch_size = self.max_batch_size
        batch_wait_timeout_s = self.batch_wait_timeout_s
        request_timeout_s = self.batch_request_timeout_s

        # Wait self.timeout_s seconds for new queue arrivals.
        iter_times = 0
        batch_start_time = time.time()
        last_logging_ts = time.time()
        while True:
            waited_batch_time_s = time.time() - batch_start_time
            if time.time() - last_logging_ts > 1:
                logging.info(
                    f"[wait_for_batch()] status, iter_times: {iter_times}, batched_items: {len(batch)}, queue: {self.queue.qsize()}, max: {max_batch_size}, waited_time: {round(waited_batch_time_s, 4)}, max: {batch_wait_timeout_s}"
                )
                last_logging_ts = time.time()

            remaining_batch_time_s = max(
                batch_wait_timeout_s - (time.time() - batch_start_time), 0
            )
            try:
                # Wait for new arrivals.
                await asyncio.wait_for(
                    self.queue_put_event.wait(), remaining_batch_time_s
                )
            except asyncio.TimeoutError:
                pass

            # try:
            #     batch.append(self.queue.get())
            # except asyncio.QueueEmpty:
            #     pass

            # Add all new arrivals to the batch.
            while len(batch) < max_batch_size and not self.queue.empty():
                try:
                    if time.time() - last_logging_ts > 1:
                        logging.info(
                            f"[wait_for_batch()] status, iter_times: {iter_times}, batched_items: {len(batch)}, queue: {self.queue.qsize()}, max: {max_batch_size}, waited_time: {round(waited_batch_time_s, 4)}, max: {batch_wait_timeout_s}"
                        )
                        last_logging_ts = time.time()

                    single_request: _SingleRequest = self.queue.get_nowait()
                    request_data = single_request.request_data
                    if time.time() - request_data.request_time >= request_timeout_s:
                        logging.warning(
                            f"[wait_for_batch()] timeout error, request_id: {request_data.request_id}, interval: {time.time() - request_data.request_time}, queue: {self.queue.qsize()}, max: {max_batch_size}"
                        )
                        single_request.future.set_exception(
                            SystemOverloadException(
                                status_code=429,
                                detail=f"system overload, id: {request_data.request_id}",
                            )
                        )
                    else:
                        batch.append(single_request)
                except asyncio.queues.QueueEmpty:
                    pass

                iter_times += 1

            self.queue_put_event.clear()

            if len(batch) >= max_batch_size:
                break

            if len(batch) > 0 and waited_batch_time_s >= batch_wait_timeout_s:
                break

            # await asyncio.sleep(0.001)

        self._metrics_triton_batcher_batched_items.set(len(batch))
        self._metrics_triton_batcher_waited_batch_time.set(round(waited_batch_time_s, 4))
        self._metrics_triton_batcher_pending_queue_size.set(self.queue.qsize())

        logging.info(
            f"[wait_for_batch()] return batch, iter_times: {iter_times}, batched_items: {len(batch)}, queue: {self.queue.qsize()}, max: {max_batch_size}, waited_time: {round(waited_batch_time_s, 4)}, max: {batch_wait_timeout_s}"
        )

        return batch

    def _validate_results(
        self, results: Iterable[Any], input_batch_length: int
    ) -> None:
        if len(results) != input_batch_length:
            raise RayServeException(
                "Batched function doesn't preserve batch size. "
                f"The input list has length {input_batch_length} but the "
                f"returned list has length {len(results)}."
            )

    async def _consume_func_generator(
        self,
        func_generator: AsyncGenerator,
        initial_futures: List[asyncio.Future],
        input_batch_length: int,
    ) -> None:
        """Consumes batch function generator.

        This function only runs if the function decorated with @serve.batch
        is a generator.
        """

        logging.info(
            f"sssss - [_consume_func_generator()] - 0, func_generator: {func_generator}, initial_futures: {initial_futures}, batch_size: {input_batch_length}"
        )

        FINISHED_TOKEN = None

        try:
            futures = initial_futures
            start_time = time.time()
            async for results in func_generator:
                self._validate_results(results, input_batch_length)
                next_futures = []
                time_cost = time.time() - start_time
                # print(
                #     f"sssss - [_consume_func_generator()] - 1, results num: {len(results)}, futures num: {len(futures)}, time_cost: {time_cost}"
                # )

                for result, future in zip(results, futures):
                    # print(
                    #     f"sssss - _consume_func_generator() - 2, result: {result}, future: {future}"
                    # )
                    # future.set_exception(ValueError("test error"))
                    try:
                        if future is FINISHED_TOKEN:
                            # This caller has already terminated.
                            next_futures.append(FINISHED_TOKEN)
                        elif result in [StopIteration, StopAsyncIteration]:
                            # User's code returned sentinel. No values left
                            # for caller. Terminate iteration for caller.
                            future.set_exception(StopAsyncIteration)
                            next_futures.append(FINISHED_TOKEN)
                        else:
                            next_future = get_or_create_event_loop().create_future()
                            future.set_result(_GeneratorResult(result, next_future))
                            next_futures.append(next_future)
                    except asyncio.exceptions.InvalidStateError:
                        logging.warning(
                            f"[_consume_func_generator() - 1] InvalidStateError: invalid state, result: {result}"
                        )
                        next_futures.append(FINISHED_TOKEN)
                        future = FINISHED_TOKEN

                futures = next_futures
                await asyncio.sleep(0.001)
                # await asyncio.sleep(1)  # debug

            for future in futures:
                try:
                    if future is not FINISHED_TOKEN:
                        future.set_exception(StopAsyncIteration)
                except asyncio.exceptions.InvalidStateError:
                    logging.warning(
                        f"[_consume_func_generator() - 2] InvalidStateError: invalid state, result: {result}"
                    )
                    future = FINISHED_TOKEN

        except Exception as e:
            for future in futures:
                if future is not FINISHED_TOKEN:
                    future.set_exception(e)

    async def _process_batches(self, func: Callable) -> None:
        """Loops infinitely and processes queued request batches."""

        async def run_consume_func_generator(self_arg, request_datas, futures):
            if self_arg is not None:
                # print(
                #     f"xxxxxx - 00, self_arg: {self_arg}, request_datas: {request_datas}"
                # )
                func_future_or_generator = func(self_arg, request_datas)
            # Normal function call.
            else:
                # print(f"xxxxxx - 01, request_datas: {request_datas}")
                func_future_or_generator = func(request_datas)

            if isasyncgenfunction(func):
                # print("xxxxxx - 10")
                # !!!!!!! BLOCKED
                func_generator = func_future_or_generator
                start_time = time.time()
                logging.info("xxxxxx [run_consume_func_generator] - BLOCKED 0")
                await self._consume_func_generator(func_generator, futures, len(batch))
                # task = asyncio.create_task(
                #     self._consume_func_generator(func_generator, futures, len(batch))
                # )
                # with concurrent.futures.ProcessPoolExecutor() as pool:
                #     result = await asyncio.run_in_executor(
                #         pool, cpu_bound)
                #     print('custom process pool', result)

                # asyncio.run_coroutine_threadsafe(self)
                time_cost = time.time() - start_time
                logging.info(
                    f"xxxxxx [run_consume_func_generator] - BLOCKED 1, time cost: {round(time_cost, 4)}"
                )
            else:
                try:
                    # print("xxxxxx - 2")
                    func_future = func_future_or_generator
                    results = await func_future
                    self._validate_results(results, len(batch))
                    for result, future in zip(results, futures):
                        future.set_result(result)
                except Exception as e:
                    for future in futures:
                        future.set_exception(e)

        logging.info(f"tttt - _process_batches(): func: {func}")
        counter = 0
        background_tasks = set()
        while True:
            self._metrics_triton_batcher_batch_counter.set(counter)
            self._metrics_triton_batcher_concurrency_tasks.set(len(background_tasks))

            # if counter % 100 == 0:
            logging.info(
                f"tttt 0 - _process_batches.wait_for_batch() start, counter: {counter}, background_tasks: {len(background_tasks)}"
            )

            try:
                start_time = time.time()
                batch: List[_SingleRequest] = await self.wait_for_batch()
                time_cost = time.time() - start_time
                logging.info(
                    f"tttt 1 - _process_batches.wait_for_batch done: len: {len(batch)}, time_cost: {round(time_cost, 4)}"
                )

                start_time = time.time()
                assert len(batch) > 0
                # self_arg = batch[0].self_arg
                self_arg = None
                # args, kwargs = _batch_args_kwargs([item.flattened_args for item in batch])
                request_ids = []
                request_datas = []
                futures = []
                for item in batch:
                    request_ids.append(item.request_data.request_id)
                    request_datas.append(item.request_data)
                    futures.append(item.future)
                # print("xxxxxx-_process_batches()")

                # Method call.
                # await run_consume_func_generator(self_arg, request_datas, futures)  # debug
                task = asyncio.create_task(
                    run_consume_func_generator(self_arg, request_datas, futures)
                )

                # Add task to the set. This creates a strong reference.
                background_tasks.add(task)

                # To prevent keeping references to finished tasks forever,
                # make each task remove its own reference from the set after
                # completion:
                task.add_done_callback(background_tasks.discard)
                time_cost = time.time() - start_time
                logging.info(
                    f"tttt 2 - _process_batches.run_consume_func_generator done: len: {len(batch)}, time_cost: {round(time_cost, 4)}"
                )
            except Exception as exc:
                logging.error(
                    f"[process_batch] error while wait_for_batch or consume_generator, requests: {request_ids}, {str(exc)}",
                    exc_info=exc,
                )

            # await asyncio.sleep(0.001)
            counter += 1

        logging.info("xxxxxx done")

    def __del__(self):
        logging.info("sssss __del__")

        if (
            self._handle_batch_task is None
            or not get_or_create_event_loop().is_running()
        ):
            return

        # TODO(edoakes): although we try to gracefully shutdown here, it still
        # causes some errors when the process exits due to the asyncio loop
        # already being destroyed.
        self._handle_batch_task.cancel()


# class _BatchQueue:
#     def __init__(
#         self,
#         max_batch_size: int,
#         batch_wait_timeout_s: float,
#         handle_batch_func: Optional[Callable] = None,
#     ) -> None:
#         """Async queue that accepts individual items and returns batches.

#         Respects max_batch_size and timeout_s; a batch will be returned when
#         max_batch_size elements are available or the timeout has passed since
#         the previous get.

#         If handle_batch_func is passed in, a background coroutine will run to
#         poll from the queue and call handle_batch_func on the results.

#         Cannot be pickled.

#         Arguments:
#             max_batch_size: max number of elements to return in a batch.
#             timeout_s: time to wait before returning an incomplete
#                 batch.
#             handle_batch_func(Optional[Callable]): callback to run in the
#                 background to handle batches if provided.
#         """
#         print(f"kkkkk - _BatchQueue:init(), handle_batch_func: {handle_batch_func}")
#         self.queue: asyncio.Queue[_SingleRequest] = asyncio.Queue()
#         self.max_batch_size = max_batch_size
#         self.batch_wait_timeout_s = batch_wait_timeout_s
#         self.queue_put_event = asyncio.Event()

#         self._handle_batch_task = None
#         if handle_batch_func is not None:
#             print(
#                 "kkkkk-1 [_BatchQueue:init()] create_task, _process_batches(handle_batch_func)"
#             )
#             self._handle_batch_task = get_or_create_event_loop().create_task(
#                 self._process_batches(handle_batch_func)
#             )

#     def put(self, request: Tuple[_SingleRequest, asyncio.Future]) -> None:
#         self.queue.put_nowait(request)
#         self.queue_put_event.set()

#     async def wait_for_batch(self) -> List[Any]:
#         """Wait for batch respecting self.max_batch_size and self.timeout_s.

#         Returns a batch of up to self.max_batch_size items. Waits for up to
#         to self.timeout_s after receiving the first request that will be in
#         the next batch. After the timeout, returns as many items as are ready.

#         Always returns a batch with at least one item - will block
#         indefinitely until an item comes in.
#         """

#         print(f"dddddd - wait_for_batch()")

#         batch = []
#         batch.append(await self.queue.get())

#         # Cache current max_batch_size and batch_wait_timeout_s for this batch.
#         max_batch_size = self.max_batch_size
#         batch_wait_timeout_s = self.batch_wait_timeout_s

#         # Wait self.timeout_s seconds for new queue arrivals.
#         batch_start_time = time.time()
#         while True:
#             print(f"dddddd - wait_for_batch(): loop")

#             remaining_batch_time_s = max(
#                 batch_wait_timeout_s - (time.time() - batch_start_time), 0
#             )
#             try:
#                 # Wait for new arrivals.
#                 await asyncio.wait_for(
#                     self.queue_put_event.wait(), remaining_batch_time_s
#                 )
#             except asyncio.TimeoutError:
#                 pass

#             # Add all new arrivals to the batch.
#             while len(batch) < max_batch_size and not self.queue.empty():
#                 batch.append(self.queue.get_nowait())
#             self.queue_put_event.clear()

#             if (
#                 time.time() - batch_start_time >= batch_wait_timeout_s
#                 or len(batch) >= max_batch_size
#             ):
#                 break

#         print(f"dddddd - wait_for_batch(): return batch, {len(batch)}")

#         return batch

#     def _validate_results(
#         self, results: Iterable[Any], input_batch_length: int
#     ) -> None:
#         if len(results) != input_batch_length:
#             raise RayServeException(
#                 "Batched function doesn't preserve batch size. "
#                 f"The input list has length {input_batch_length} but the "
#                 f"returned list has length {len(results)}."
#             )

#     async def _consume_func_generator(
#         self,
#         func_generator: AsyncGenerator,
#         initial_futures: List[asyncio.Future],
#         input_batch_length: int,
#     ) -> None:
#         """Consumes batch function generator.

#         This function only runs if the function decorated with @serve.batch
#         is a generator.
#         """

#         print(
#             f"sssss - _consume_func_generator(), func_generator: {func_generator}, initial_futures: {initial_futures}, input_batch_length: {input_batch_length}"
#         )

#         FINISHED_TOKEN = None

#         try:
#             futures = initial_futures
#             print(
#                 f"sssss - _consume_func_generator() - 0, {len(futures)} futures: {futures}"
#             )

#             async for results in func_generator:
#                 self._validate_results(results, input_batch_length)
#                 next_futures = []
#                 print(
#                     f"sssss - _consume_func_generator() - 1, {len(results)} results: {results}"
#                 )
#                 for result, future in zip(results, futures):
#                     print(
#                         f"sssss - _consume_func_generator() - 2, result: {result}, future: {future}"
#                     )
#                     if future is FINISHED_TOKEN:
#                         # This caller has already terminated.
#                         next_futures.append(FINISHED_TOKEN)
#                     elif result in [StopIteration, StopAsyncIteration]:
#                         # User's code returned sentinel. No values left
#                         # for caller. Terminate iteration for caller.
#                         future.set_exception(StopAsyncIteration)
#                         next_futures.append(FINISHED_TOKEN)
#                     else:
#                         next_future = get_or_create_event_loop().create_future()
#                         future.set_result(_GeneratorResult(result, next_future))
#                         next_futures.append(next_future)
#                 futures = next_futures

#             for future in futures:
#                 if future is not FINISHED_TOKEN:
#                     future.set_exception(StopAsyncIteration)
#         except Exception as e:
#             for future in futures:
#                 if future is not FINISHED_TOKEN:
#                     future.set_exception(e)

#     async def _process_batches(self, func: Callable) -> None:
#         """Loops infinitely and processes queued request batches."""

#         while True:
#             print(f"tttt - _process_batches(): func: {func}")
#             start_time = time.time()
#             batch: List[_SingleRequest] = await self.wait_for_batch()
#             time_cost = time.time() - start_time
#             print(
#                 f"tttt 1 - wait_for_batch: len: {len(batch)} batch: {batch}, time_cost: {round(time_cost, 4)}"
#             )

#             assert len(batch) > 0
#             self_arg = batch[0].self_arg
#             args, kwargs = _batch_args_kwargs([item.flattened_args for item in batch])
#             futures = [item.future for item in batch]
#             print("xxxxxx-_process_batches()")
#             # Method call.
#             if self_arg is not None:
#                 print(
#                     f"xxxxxx - 00, self_arg: {self_arg}, args: {args}, kwargs: {kwargs}"
#                 )
#                 func_future_or_generator = func(self_arg, *args, **kwargs)
#             # Normal function call.
#             else:
#                 print(f"xxxxxx - 01, args: {args}, kwargs: {kwargs}")
#                 func_future_or_generator = func(*args, **kwargs)

#             if isasyncgenfunction(func):
#                 print("xxxxxx - 10")
#                 # !!!!!!! BLOCKED
#                 func_generator = func_future_or_generator
#                 start_time = time.time()
#                 print("xxxxxx - BLOCKED 0")
#                 await self._consume_func_generator(func_generator, futures, len(batch))
#                 time_cost = time.time() - start_time
#                 print(f"xxxxxx - BLOCKED 1, time cost: {round(time_cost, 4)}")
#             else:
#                 try:
#                     print("xxxxxx - 2")
#                     func_future = func_future_or_generator
#                     results = await func_future
#                     self._validate_results(results, len(batch))
#                     for result, future in zip(results, futures):
#                         future.set_result(result)
#                 except Exception as e:
#                     for future in futures:
#                         future.set_exception(e)

#         print("xxxxxx done")

#     def __del__(self):
#         if (
#             self._handle_batch_task is None
#             or not get_or_create_event_loop().is_running()
#         ):
#             return

#         # TODO(edoakes): although we try to gracefully shutdown here, it still
#         # causes some errors when the process exits due to the asyncio loop
#         # already being destroyed.
#         self._handle_batch_task.cancel()


class _LazyBatchQueueWrapper:
    """Stores a _BatchQueue and updates its settings.

    _BatchQueue cannot be pickled, you must construct it lazily
    at runtime inside a replica. This class initializes a queue only upon
    first access.
    """

    def __init__(
        self,
        max_batch_size: int = 10,
        batch_wait_timeout_s: float = 0.0,
        batch_request_timeout_s: float = 5.0,
        handle_batch_func: Optional[Callable] = None,
        batch_queue_cls: Type[_BatchQueue2] = _BatchQueue2,
    ):
        logging.info(
            f"www _LazyBatchQueueWrapper:init(), handle_batch_func: {handle_batch_func}, batch_queue_cls: {batch_queue_cls}"
        )
        self._queue: Type[_BatchQueue2] = None
        self.max_batch_size = max_batch_size
        self.batch_wait_timeout_s = batch_wait_timeout_s
        self.batch_request_timeout_s = batch_request_timeout_s
        self.handle_batch_func = handle_batch_func
        self.batch_queue_cls = batch_queue_cls

    @property
    def queue(self) -> Type[_BatchQueue2]:
        """Returns _BatchQueue.

        Initializes queue when called for the first time.
        """
        if self._queue is None:
            logging.info(
                "hhhhhh [_LazyBatchQueueWrapper:queue()] - Initializes _BatchQueue when called for the first time."
            )
            self._queue = self.batch_queue_cls(
                self.max_batch_size,
                self.batch_wait_timeout_s,
                self.batch_request_timeout_s,
                self.handle_batch_func,
            )
        return self._queue

    def set_max_batch_size(self, new_max_batch_size: int) -> None:
        """Updates queue's max_batch_size."""

        self.max_batch_size = new_max_batch_size

        if self._queue is not None:
            self._queue.max_batch_size = new_max_batch_size

    def set_batch_wait_timeout_s(self, new_batch_wait_timeout_s: float) -> None:
        self.batch_wait_timeout_s = new_batch_wait_timeout_s

        if self._queue is not None:
            self._queue.batch_wait_timeout_s = new_batch_wait_timeout_s

    def get_max_batch_size(self) -> int:
        return self.max_batch_size

    def get_batch_wait_timeout_s(self) -> float:
        return self.batch_wait_timeout_s


# def _validate_max_batch_size(max_batch_size):
#     if not isinstance(max_batch_size, int):
#         if isinstance(max_batch_size, float) and max_batch_size.is_integer():
#             max_batch_size = int(max_batch_size)
#         else:
#             raise TypeError(
#                 f"max_batch_size must be integer >= 1, got {max_batch_size}"
#             )

#     if max_batch_size < 1:
#         raise ValueError(
#             f"max_batch_size must be an integer >= 1, got {max_batch_size}"
#         )


# def _validate_batch_wait_timeout_s(batch_wait_timeout_s):
#     if not isinstance(batch_wait_timeout_s, (float, int)):
#         raise TypeError(
#             "batch_wait_timeout_s must be a float >= 0, " f"got {batch_wait_timeout_s}"
#         )

#     if batch_wait_timeout_s < 0:
#         raise ValueError(
#             "batch_wait_timeout_s must be a float >= 0, " f"got {batch_wait_timeout_s}"
#         )


# T = TypeVar("T")
# R = TypeVar("R")
# F = TypeVar("F", bound=Callable[[List[T]], List[R]])
# G = TypeVar("G", bound=Callable[[T], R])


# # Normal decorator use case (called with no arguments).
# @overload
# def batch(func: F) -> G:
#     pass


# # "Decorator factory" use case (called with arguments).
# @overload
# def batch(
#     max_batch_size: int = 10,
#     batch_wait_timeout_s: float = 0.0,
# ) -> Callable[[F], G]:
#     pass


# @PublicAPI(stability="beta")
# def batch(
#     _func: Optional[Callable] = None,
#     max_batch_size: int = 10,
#     batch_wait_timeout_s: float = 0.0,
#     *,
#     batch_queue_cls: Type[_BatchQueue] = _BatchQueue,
# ):
#     print(f"aaaaa: [batch()] _func: {_func}, batch_queue_cls: {batch_queue_cls}")

#     """Converts a function to asynchronously handle batches.

#     The function can be a standalone function or a class method. In both
#     cases, the function must be `async def` and take a list of objects as
#     its sole argument and return a list of the same length as a result.

#     When invoked, the caller passes a single object. These will be batched
#     and executed asynchronously once there is a batch of `max_batch_size`
#     or `batch_wait_timeout_s` has elapsed, whichever occurs first.

#     `max_batch_size` and `batch_wait_timeout_s` can be updated using setter
#     methods from the batch_handler (`set_max_batch_size` and
#     `set_batch_wait_timeout_s`).

#     Example:

#     .. code-block:: python

#             from ray import serve
#             from starlette.requests import Request

#             @serve.deployment
#             class BatchedDeployment:
#                 @serve.batch(max_batch_size=10, batch_wait_timeout_s=0.1)
#                 async def batch_handler(self, requests: List[Request]) -> List[str]:
#                     response_batch = []
#                     for r in requests:
#                         name = (await requests.json())["name"]
#                         response_batch.append(f"Hello {name}!")

#                     return response_batch

#                 def update_batch_params(self, max_batch_size, batch_wait_timeout_s):
#                     self.batch_handler.set_max_batch_size(max_batch_size)
#                     self.batch_handler.set_batch_wait_timeout_s(batch_wait_timeout_s)

#                 async def __call__(self, request: Request):
#                     return await self.batch_handler(request)

#             app = BatchedDeployment.bind()

#     Arguments:
#         max_batch_size: the maximum batch size that will be executed in
#             one call to the underlying function.
#         batch_wait_timeout_s: the maximum duration to wait for
#             `max_batch_size` elements before running the current batch.
#         batch_queue_cls: the class to use for the underlying batch queue.
#     """
#     # `_func` will be None in the case when the decorator is parametrized.
#     # See the comment at the end of this function for a detailed explanation.
#     if _func is not None:
#         if not callable(_func):
#             raise TypeError(
#                 "@serve.batch can only be used to decorate functions or methods."
#             )

#         if not iscoroutinefunction(_func):
#             raise TypeError("Functions decorated with @serve.batch must be 'async def'")

#     _validate_max_batch_size(max_batch_size)
#     _validate_batch_wait_timeout_s(batch_wait_timeout_s)

#     def _batch_decorator(_func):
#         lazy_batch_queue_wrapper = _LazyBatchQueueWrapper(
#             max_batch_size,
#             batch_wait_timeout_s,
#             _func,
#             batch_queue_cls,
#         )

#         print("bbb - _batch_decorator() start")

#         async def batch_handler_generator(
#             first_future: asyncio.Future,
#         ) -> AsyncGenerator:
#             """Generator that handles generator batch functions."""

#             future = first_future
#             while True:
#                 try:
#                     print(f"yyy-batch_handler_generator(), future: {future}")
#                     start_time = time.time()
#                     async_response: _GeneratorResult = await future
#                     time_cost = time.time() - start_time
#                     print(
#                         f"yyy-batch_handler_generator(), done future: {future}, time_cost: {round(time_cost, 4)}"
#                     )
#                     future = async_response.next_future
#                     yield async_response.result
#                     await asyncio.sleep(0.001)
#                 except StopAsyncIteration:
#                     break

#                 print("yyy-done")

#         def enqueue_request(args, kwargs) -> asyncio.Future:
#             self = extract_self_if_method_call(args, _func)
#             flattened_args: List = flatten_args(extract_signature(_func), args, kwargs)

#             print(
#                 f"vvvv-0 [enqueue_request()], self: {self}, args: {args}, kwargs: {kwargs}, _func: {_func}, flattened_args: {flattened_args}"
#             )
#             if self is None:
#                 # For functions, inject the batch queue as an
#                 # attribute of the function.
#                 batch_queue_object = _func
#             else:
#                 # For methods, inject the batch queue as an
#                 # attribute of the object.
#                 batch_queue_object = self
#                 # Trim the self argument from methods
#                 flattened_args = flattened_args[2:]

#             batch_queue = lazy_batch_queue_wrapper.queue

#             print(f"flattened_args: {flattened_args}")

#             # Magic batch_queue_object attributes that can be used to change the
#             # batch queue attributes on the fly.
#             # This is purposefully undocumented for now while we figure out
#             # the best API.
#             if hasattr(batch_queue_object, "_ray_serve_max_batch_size"):
#                 new_max_batch_size = getattr(
#                     batch_queue_object, "_ray_serve_max_batch_size"
#                 )
#                 _validate_max_batch_size(new_max_batch_size)
#                 batch_queue.max_batch_size = new_max_batch_size

#             if hasattr(batch_queue_object, "_ray_serve_batch_wait_timeout_s"):
#                 new_batch_wait_timeout_s = getattr(
#                     batch_queue_object, "_ray_serve_batch_wait_timeout_s"
#                 )
#                 _validate_batch_wait_timeout_s(new_batch_wait_timeout_s)
#                 batch_queue.batch_wait_timeout_s = new_batch_wait_timeout_s

#             future = get_or_create_event_loop().create_future()
#             batch_queue.put(_SingleRequest(self, flattened_args, future))
#             print("vvv-done")
#             return future

#         # TODO (shrekris-anyscale): deprecate batch_queue_cls argument and
#         # convert batch_wrapper into a class once `self` argument is no
#         # longer needed in `enqueue_request`.
#         @wraps(_func)
#         def generator_batch_wrapper(*args, **kwargs):
#             print(f"ccc - [generator_batch_wrapper()], args: {args}, kwargs: {kwargs}")
#             first_future = enqueue_request(args, kwargs)
#             print(
#                 f"ccc2 - [generator_batch_wrapper()], args: {args}, kwargs: {kwargs}, first_future: {first_future}"
#             )
#             generator = batch_handler_generator(first_future)
#             print(
#                 f"ccc3 - [generator_batch_wrapper()], args: {args}, kwargs: {kwargs}, generator: {generator}"
#             )
#             return generator

#         @wraps(_func)
#         async def batch_wrapper(*args, **kwargs):
#             print(f"ccc - [batch_wrapper()], args: {args}, kwargs: {kwargs}")
#             # This will raise if the underlying call raised an exception.
#             return await enqueue_request(args, kwargs)

#         if isasyncgenfunction(_func):
#             # entry
#             wrapper = generator_batch_wrapper
#         else:
#             wrapper = batch_wrapper

#         # We store the lazy_batch_queue_wrapper's getters and setters as
#         # batch_wrapper attributes, so they can be accessed in user code.
#         wrapper._get_max_batch_size = lazy_batch_queue_wrapper.get_max_batch_size
#         wrapper._get_batch_wait_timeout_s = (
#             lazy_batch_queue_wrapper.get_batch_wait_timeout_s
#         )
#         wrapper.set_max_batch_size = lazy_batch_queue_wrapper.set_max_batch_size
#         wrapper.set_batch_wait_timeout_s = (
#             lazy_batch_queue_wrapper.set_batch_wait_timeout_s
#         )

#         print(f"bbb - _batch_decorator() return, wrapper: {wrapper}")

#         return wrapper

#     # Unfortunately, this is required to handle both non-parametrized
#     # (@serve.batch) and parametrized (@serve.batch(**kwargs)) usage.
#     # In the former case, `serve.batch` will be called with the underlying
#     # function as the sole argument. In the latter case, it will first be
#     # called with **kwargs, then the result of that call will be called
#     # with the underlying function as the sole argument (i.e., it must be a
#     # "decorator factory.").
#     if callable(_func):
#         print(f"aaabbb 0: [batch()] return _batch_decorator(_func)")
#         return _batch_decorator(_func)
#     else:
#         print(f"aaabbb 1: [batch()]  return _batch_decorator")
#         return _batch_decorator
