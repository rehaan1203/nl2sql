"""Query history and conversation session routing."""
import logging
from contextlib import asynccontextmanager
import aiosqlite
from fastapi import APIRouter, Request, HTTPException

import app.api.deps as deps

logger = logging.getLogger(__name__)
router = APIRouter(tags=["History"])


@asynccontextmanager
async def _connect_history_db():
    deps.HISTORY_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(str(deps.HISTORY_DB_PATH)) as db:
        await db.execute("PRAGMA journal_mode=WAL;")
        await db.execute("PRAGMA busy_timeout=5000;")
        yield db


@router.post("/history")
async def save_history(item: dict):
    """Save natural language query and SQL execution to history."""
    try:
        async with _connect_history_db() as db:
            await db.execute('''
                INSERT INTO query_history 
                (natural_language, sql, row_count, execution_time_ms, success, error, explanation)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (
                item.get("natural_language"),
                item.get("sql"),
                item.get("row_count", 0),
                item.get("execution_time_ms", 0),
                item.get("success", True),
                item.get("error"),
                item.get("explanation")
            ))
            await db.commit()
        return {"status": "success"}
    except Exception as e:
        logger.error(f"Failed to save history: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/history")
async def get_history():
    """Get recent query history."""
    try:
        async with _connect_history_db() as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute('''
                SELECT * FROM query_history 
                ORDER BY created_at DESC 
                LIMIT 50
            ''')
            rows = await cursor.fetchall()
            return {"history": [dict(row) for row in rows]}
    except Exception as e:
        logger.error(f"Failed to get history: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/history")
async def clear_history():
    """Clear all query history."""
    try:
        async with _connect_history_db() as db:
            await db.execute('DELETE FROM query_history')
            await db.commit()
        return {"status": "success", "message": "History cleared"}
    except Exception as e:
        logger.error(f"Failed to clear history: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/conversations")
async def get_conversations(request_obj: Request):
    """Get all conversation sessions for user."""
    try:
        session_id = getattr(request_obj.state, 'session_id', 'default_session')
        user_id = session_id.split(':')[0] if ':' in session_id else 'default'
        sessions = deps.redis_client.get_user_sessions(user_id)
        threads = []
        for sid in sessions:
            sid_str = sid if isinstance(sid, str) else sid.decode('utf-8')
            meta = deps.redis_client.get_session_meta(sid_str)
            if meta:
                meta['session_id'] = sid_str
                history = deps.redis_client.get_conversation(sid_str, limit=50)
                meta['message_count'] = len(history)
                threads.append(meta)
        threads.sort(key=lambda x: x.get('created_at', ''), reverse=True)
        return threads
    except Exception as e:
        logger.error(f"Failed to fetch conversations: {e}")
        return []


@router.get("/conversations/{session_id}")
async def get_conversation_history(session_id: str):
    """Get conversation history for a specific session."""
    try:
        history = deps.redis_client.get_conversation(session_id, limit=50)
        meta = deps.redis_client.get_session_meta(session_id)
        return {
            "meta": meta,
            "history": history
        }
    except Exception as e:
        logger.error(f"Failed to fetch conversation history: {e}")
        return {"meta": None, "history": []}
