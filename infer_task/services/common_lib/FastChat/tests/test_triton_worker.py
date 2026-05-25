from typing import Any
from transformers import LlamaTokenizer
from FastChat.fastchat.serve.triton_worker_util import LlamaTritonResponse
from fastchat.serve.triton_worker_util import (
    LlamaTritonInfer,
    LlamaTritonRequestBuilder,
    LlamaTritonRequest,
    LlamaTritonResponse,
    LlamaTritonResponseHandler,
)
import uuid


def test_request_builder():
    triton_address = "localhost:8101"
    triton_infer = LlamaTritonInfer(triton_address=triton_address)
    tokenizer = triton_infer.tokenizer
    request_builder = LlamaTritonRequestBuilder(tokenizer=tokenizer)

    request = LlamaTritonRequest(
        request_id=uuid.uuid4().hex,
        prompt="这组数中的奇数加起来是偶数：4、8、9、15、12、2、1。\nA：将所有奇数相加（9、15、1）得到25。答案为False。\n这组数中的奇数加起来是偶数：17、10、19、4、8、12、24。\nA：将所有奇数相加（17、19）得到36。答案为True。\n这组数中的奇数加起来是偶数：16、11、14、4、8、13、24。\nA：将所有奇数相加（11、13）得到24。答案为True。这组数中的奇数加起来是偶数：15、32、5、13、82、7、1。\nA：",
        beam_width=1,
        request_output_len=128,
        top_k=0,
        top_p=1,
        beam_search_diversity_rate=0.0,
        len_penalty=0.0,
        random_seed=0,
        temperature=0.7,
        presence_penalty=1.0,
        repetition_penalty=1.0,
        start_id=tokenizer.bos_token_id,
        end_id=tokenizer.eos_token_id,
        is_return_log_probs=True,
        echo=False,
    )
    request_builder.add_request(request=request)

    request = LlamaTritonRequest(
        request_id=uuid.uuid4().hex,
        prompt="将文本分类为中性、负面或正面。\n文本：我认为这次假期还可以。\n情感：",
        beam_width=1,
        request_output_len=512,
        top_k=0,
        top_p=1,
        beam_search_diversity_rate=0.0,
        len_penalty=0.0,
        random_seed=0,
        temperature=0.7,
        presence_penalty=1.0,
        repetition_penalty=1.0,
        start_id=tokenizer.bos_token_id,
        end_id=tokenizer.eos_token_id,
        is_return_log_probs=True,
        echo=True,
    )
    request_builder.add_request(request=request)
    request_builder.to_triton_inputs()

    return request_builder


class TestResponseHandler(LlamaTritonResponseHandler):
    def __call__(self, response: LlamaTritonResponse, exc: Exception) -> Any:
        return super().__call__(response, exc)


async def test_triton_infer():
    triton_address = "localhost:8101"
    triton_infer = LlamaTritonInfer(triton_address=triton_address)

    triton_request_id = uuid.uuid4().hex
    requests = test_request_builder().requests

    await triton_infer.infer(
        triton_request_id=triton_request_id,
        requests=requests,
        response_handler=TestResponseHandler(),
    )

    # async for result in triton_infer.infer(
    #     triton_request_id=triton_request_id,
    #     requests=requests,
    #     response_handler=TestResponseHandler(),
    # ):
    #     print(result)


import asyncio
import logging
from pylib.zlog.logger import build_logger

logging.basicConfig(level=logging.DEBUG)
logging.getLogger().handlers = []

# logger = build_logger("test_triton_worker", "test_triton_worker", f"test_triton_worker.log")

if __name__ == "__main__":
    # test_request_builder()

    asyncio.run(test_triton_infer())
