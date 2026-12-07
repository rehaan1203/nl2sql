"""Unit tests for global error_handler_middleware."""
import asyncio
from fastapi import Request
from app.middleware.error_handler import error_handler_middleware


def test_error_handler_middleware_normalizes_unhandled_exceptions():
    async def _run():
        scope = {"type": "http", "method": "GET", "path": "/boom", "headers": []}
        req = Request(scope)

        async def failing_call_next(_):
            raise RuntimeError("secret internal stack trace")

        resp = await error_handler_middleware(req, failing_call_next)
        assert resp.status_code == 500
        assert b"Internal server error" in resp.body
        assert b"secret internal stack trace" not in resp.body

    asyncio.run(_run())
