"""Session tracking middleware."""
import uuid
from datetime import datetime
from starlette.requests import Request
from app.api.deps import redis_client


async def session_middleware(request: Request, call_next):
    """Add session ID to request state and ensure session exists in Redis."""
    session_id = request.headers.get("X-Session-ID")
    if not session_id:
        session_id = str(uuid.uuid4())

    request.state.session_id = session_id

    session = redis_client.get_session(session_id)
    if not session:
        redis_client.create_session(session_id, {
            "created_at": datetime.now().isoformat(),
            "user_id": request.headers.get("X-User-ID", "anonymous")
        })

    response = await call_next(request)
    response.headers["X-Session-ID"] = session_id
    return response
