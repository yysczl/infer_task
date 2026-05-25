import logging
import traceback
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder


class SystemOverloadException(HTTPException):
    pass


####################
# Error Handler
####################
def default_exception_handler(app: FastAPI):
    @app.exception_handler(HTTPException)
    async def http_exception_handler(request, exc: HTTPException):
        logging.error(f"HTTPException[{app.title}]: {str(exc)}, trace: {traceback.format_exc()}")
        # traceback.print_exc()
        return JSONResponse(
            # ErrorResponse(message=str(exc), code=exc.status_code).dict(), status_code=exc.status_code
            status_code=exc.status_code, content={"code": exc.status_code, "message": str(exc)}
        )

    @app.exception_handler(Exception)
    async def default_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        # logger.error(f"request: {request.headers}")
        logging.error(f"Exception[{app.title}]: {str(exc)}, request headers: {request.headers}, trace: {traceback.format_exc()}")
        return JSONResponse(
            status_code=500, content={"code": 500, "message": f"System Error"}
        )
