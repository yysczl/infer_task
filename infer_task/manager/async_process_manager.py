import asyncio
import multiprocessing as mp
import traceback
from utils.logger import logger

class AsyncProcessManager:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.shutdown()
        return True

    def __init__(self, max_workers=4):
        self.completed_queue = asyncio.Queue()
        self.pending_future_num = 0
        self.mp_pool = mp.Pool(processes=max_workers)

    def submit_task(self, fn, *args):
        self.pending_future_num += 1
        self.mp_pool.apply_async(
            fn,
            args=args,
            callback=self._on_success,
            error_callback=self._on_error
        )

    def _on_success(self, result):
        self.completed_queue.put_nowait(result)
        self.pending_future_num = max(0, self.pending_future_num - 1)

    def _on_error(self, exception):
        logger.error(f"Task failed : {traceback.format_exception(exception)}")
        self.pending_future_num = max(0, self.pending_future_num - 1)

    async def get_completed_with_timeout(self, timeout=0):
        try:
            if timeout == 0:
                return self.completed_queue.get_nowait()
            else:
                return await asyncio.wait_for(self.completed_queue.get(), timeout=timeout)
        except (asyncio.QueueEmpty, asyncio.TimeoutError):
            return None
        except Exception as e:
            logger.error(f"Error getting completed task: {e}")
            return None

    def has_pending(self):
        return self.pending_future_num > 0 or self.completed_queue.qsize() > 0

    async def shutdown(self):
        worker_processes = list(self.mp_pool._pool) if hasattr(self.mp_pool, '_pool') else []
        self.mp_pool.terminate()

        await asyncio.sleep(2)
        
        for p in worker_processes:
            if p.is_alive():
                p.kill()
                logger.warning(f"Force killed unresponsive process {p.pid}")
        
        self.mp_pool.join()
        logger.info("AsyncProcessManager shutdown completed")