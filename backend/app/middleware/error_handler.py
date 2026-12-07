"""Global exception normalization middleware."""
import logging
from fastapi import Request
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


async def error_handler_middleware(request: Request, call_next):
    """Catch unhandled exceptions and return a normalized JSON error response."""
    try:
        return await call_next(request)
    except Exception as exc:
        request_id = getattr(request.state, "request_id", "unknown")
        logger.exception(f"Unhandled exception [req={request_id}] {request.method} {request.url.path}: {exc}")
        return JSONResponse(
            status_code=500,
            content={
                "detail": "Internal server error",
                "error_type": "internal_error",
                "request_id": request_id,
            },
        )
