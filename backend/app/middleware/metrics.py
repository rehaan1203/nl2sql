"""Metrics collection middleware."""
import time
from starlette.requests import Request
from app.utils.metrics import metrics


async def metrics_middleware(request: Request, call_next):
    """Track request latency and error metrics."""
    start = time.time()
    try:
        response = await call_next(request)
        duration = time.time() - start
        if "/query" in request.url.path:
            metrics.record_query_time(duration, "api_query")
        return response
    except Exception as e:
        metrics.record_error(str(type(e).__name__))
        raise
