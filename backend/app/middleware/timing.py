"""Request timing and Request-ID tracking middleware."""
import time
import logging
from uuid import uuid4
from contextvars import ContextVar
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

logger = logging.getLogger(__name__)
request_id_context = ContextVar("request_id", default=None)


class RequestIdFilter(logging.Filter):
    def filter(self, record):
        req_id = request_id_context.get()
        record.request_id = req_id if req_id else "N/A"
        return True


class RequestIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", str(uuid4()))
        request_id_context.set(request_id)
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


async def timing_middleware(request: Request, call_next):
    """Log slow requests and add processing time header."""
    start_time = time.time()
    response = await call_next(request)
    process_time = time.time() - start_time
    response.headers["X-Process-Time"] = str(process_time)
    if process_time > 2.0:
        logger.warning(f"Slow query: {request.url.path} took {process_time:.2f}s")
    return response
