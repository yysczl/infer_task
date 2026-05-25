from typing import Optional, Dict, Union


class Context:
    log_id: Optional[str] = ""
    request_id: Optional[str] = ""
    trace_code: Optional[str] = ""

    def __init__(self, log_id, request_id, trace_code):
        self.log_id = log_id
        self.request_id = request_id
        self.trace_code = trace_code

    # def __init__(self, header: Dict):
    #     self.log_id = header.get("x_bd_logid", "")
    #     self.request_id = header.get("x-request-id", "")
    #     self.trace_code = header.get("tracecode", "")


from fastapi import Header


async def fastapi_depend_context_parametes(
    x_bd_logid: Union[str, None] = Header(
        default=None, convert_underscores=False
    ),  # x_bd_logid
    x_request_id: Union[str, None] = Header(default=None),  # x-request-id
    tracecode: Union[str, None] = Header(default=None),  # tracecode
) -> Context:
    return Context(log_id=x_bd_logid, request_id=x_request_id, trace_code=tracecode)
