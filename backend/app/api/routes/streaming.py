"""Server-Sent Events (SSE) Streaming Route for Real-Time Query Execution.

Exposes POST /api/v1/query/stream (and backward-compatible alias POST /api/query/stream)
yielding Server-Sent Events with keepalive heartbeats and granular neural milestones.
"""
import os
import gc
import tempfile
import logging
from typing import Optional
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

import app.api.deps as deps
from app.ai.stream_orchestrator import get_stream_orchestrator

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Streaming Query"])


class StreamQueryRequest(BaseModel):
    natural_language: str = Field(..., description="User's natural language question")
    session_id: Optional[str] = Field("default_session", description="Session identifier for multi-turn conversations")
    current_table: Optional[str] = Field(None, description="Optional focused table context")
    database_url: Optional[str] = Field(None, description="Optional database override URL")
    temperature: Optional[float] = Field(0.1, description="Sampling temperature for LLM")


@router.post("/query/stream")
async def stream_query_endpoint(request: Request, body: StreamQueryRequest):
    """
    Execute natural language query with real-time Server-Sent Events (SSE).
    Emits start, milestone, result, error, and done events with ping heartbeats.
    """
    session_id = body.session_id or getattr(request.state, "session_id", "default_session")

    # 1. Rate Limiting Check
    if not deps.redis_client.check_rate_limit(session_id, limit=20, window=60):
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Please wait a moment.")

    orchestrator = get_stream_orchestrator()

    # Resolve database URL context (including uploaded DBs)
    temp_path = None
    resolved_db_url = body.database_url
    db_context = "default"

    if not resolved_db_url:
        active_db_hash = deps.redis_client.get_active_database(session_id)
        if active_db_hash:
            file_data = deps.redis_client.get_uploaded_file(session_id, active_db_hash)
            if file_data:
                f = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
                f.write(file_data)
                f.close()
                temp_path = f.name
                safe_path = temp_path.replace('\\', '/')
                resolved_db_url = f"sqlite:///{safe_path}"
                db_context = active_db_hash
            else:
                resolved_db_url = deps.active_database_path
        else:
            resolved_db_url = deps.active_database_path

    async def safe_event_stream():
        try:
            async for event in orchestrator.stream_query(
                natural_language=body.natural_language,
                session_id=session_id,
                current_table=body.current_table,
                database_url=resolved_db_url,
                db_context=db_context,
                temperature=body.temperature or 0.1
            ):
                yield event
        finally:
            if temp_path:
                gc.collect()
                if os.path.exists(temp_path):
                    try:
                        os.unlink(temp_path)
                    except Exception as err:
                        logger.warning(f"Could not delete temp streaming db {temp_path}: {err}")

    return StreamingResponse(
        safe_event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "Content-Type": "text/event-stream; charset=utf-8"
        }
    )
