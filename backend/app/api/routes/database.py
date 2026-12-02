"""Database upload, list, switch, reset, delete, and metadata routing."""
import os
import gc
import tempfile
import logging
import aiosqlite
from fastapi import APIRouter, Request, HTTPException, UploadFile, File

import app.api.deps as deps
from app.config import settings
from app.services.schema_manager import SchemaManager
from app.ai.agents import SQLQueryAgent
from app.services.sql_validator import SQLValidator
from app.services.safe_executor import SafeExecutor
from app.rag.vector_store import VectorStore
from app.rag.embedding_service import get_embedding_service

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Database"])


@router.post("/database/upload")
async def upload_database(request_obj: Request, file: UploadFile = File(...)):
    """Upload custom SQLite database file and register in Redis."""
    try:
        session_id = getattr(request_obj.state, 'session_id', 'default_session')
        content = await file.read()

        if not content[:16].startswith(b'SQLite format 3'):
            raise HTTPException(status_code=400, detail="Invalid SQLite database file")

        with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
            f.write(content)
            temp_path = f.name

        try:
            async with aiosqlite.connect(temp_path) as conn:
                cursor = await conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                )
                tables = await cursor.fetchall()
                table_names = [t[0] for t in tables]
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

        metadata = {
            "tables": table_names,
            "total_rows": 0
        }

        current_active = deps.redis_client.get_active_database(session_id)
        file_hash = deps.redis_client.store_uploaded_file(
            user_id=session_id,
            file_data=content,
            filename=file.filename,
            metadata=metadata
        )

        switched_active = False
        if not current_active:
            deps.redis_client.set_active_database(session_id, file_hash)
            switched_active = True

            # Dynamic re-indexing of CRAG and Vector store for uploaded DB
            with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
                f.write(content)
                temp_p = f.name
            try:
                safe_p = temp_p.replace('\\', '/')
                deps.refresh_database_schema(f"sqlite:///{safe_p}", session_id=session_id)
            finally:
                gc.collect()
                if os.path.exists(temp_p):
                    try:
                        os.remove(temp_p)
                    except Exception:
                        pass

            if deps.schema_manager:
                deps.schema_manager.invalidate_cache()

            if deps.agent and hasattr(deps.agent, 'explainer'):
                deps.agent.explainer.invalidate_cache()

        return {
            "success": True,
            "message": f"Database '{file.filename}' uploaded successfully",
            "file_hash": file_hash,
            "tables": table_names,
            "tables_count": len(table_names),
            "switched_active": switched_active
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Upload failed: {e}")
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")


@router.get("/database/list")
async def list_databases(request_obj: Request):
    """Get list of user's uploaded databases from Redis."""
    try:
        session_id = getattr(request_obj.state, 'session_id', None)
        if not session_id:
            return {"databases": []}

        files = deps.redis_client.get_user_files(session_id)
        databases = []
        for file_hash in files:
            meta = deps.redis_client.get_file_metadata(session_id, file_hash)
            if meta:
                databases.append(meta)

        return {"databases": databases}
    except Exception as e:
        logger.error(f"Failed to list databases: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/database/switch/{file_hash}")
async def switch_database(file_hash: str, request_obj: Request):
    """Switch active database in Redis for current session."""
    try:
        session_id = getattr(request_obj.state, 'session_id', None)
        if not session_id:
            raise HTTPException(status_code=401, detail="No session found")

        meta = deps.redis_client.get_file_metadata(session_id, file_hash)
        if not meta:
            raise HTTPException(status_code=404, detail="Database not found")

        if deps.redis_client.set_active_database(session_id, file_hash):
            file_data = deps.redis_client.get_uploaded_file(session_id, file_hash)
            if file_data:
                with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
                    f.write(file_data)
                    temp_p = f.name
                try:
                    safe_p = temp_p.replace('\\', '/')
                    deps.refresh_database_schema(f"sqlite:///{safe_p}", session_id=session_id)
                finally:
                    gc.collect()
                    if os.path.exists(temp_p):
                        try:
                            os.remove(temp_p)
                        except Exception:
                            pass
            return {"success": True, "message": "Database switched"}
        else:
            raise HTTPException(status_code=500, detail="Failed to switch database")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to switch database: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/database/reset")
async def reset_database():
    """Reset to default database."""
    try:
        default_db = settings.database_url

        if deps.agent and hasattr(deps.agent, 'db') and hasattr(deps.agent.db, '_engine'):
            deps.agent.db._engine.dispose()
        if deps.schema_manager and hasattr(deps.schema_manager, 'engine'):
            deps.schema_manager.engine.dispose()

        deps.active_database_path = default_db
        deps.schema_manager = SchemaManager(default_db, load_embeddings=False)
        deps.agent = SQLQueryAgent(
            database_url=default_db,
            model=settings.ai_model
        )
        deps.validator = SQLValidator(deps.agent.llm, deps.schema_manager)
        deps.executor = SafeExecutor(
            database_url=default_db,
            timeout_seconds=settings.query_timeout_seconds
        )

        session_id = getattr(request_obj.state, 'session_id', None)
        if session_id:
            deps.redis_client.delete_active_database(session_id)
            deps.redis_client.clear_schema_suggestions(session_id)

        embedding_svc = get_embedding_service()
        deps.vector_store = VectorStore(embedding_svc)
        deps.refresh_database_schema(default_db, session_id=session_id)

        return {"success": True, "message": "Reset to default database"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Reset failed: {str(e)}")


@router.delete("/database/{file_hash}")
async def delete_database(file_hash: str, request_obj: Request):
    """Delete an uploaded database from Redis."""
    try:
        session_id = getattr(request_obj.state, 'session_id', None)
        if not session_id:
            raise HTTPException(status_code=401, detail="No session found")

        if file_hash == "active":
            file_hash = deps.redis_client.get_active_database(session_id)
            if not file_hash:
                raise HTTPException(status_code=404, detail="No active database found")

        meta = deps.redis_client.get_file_metadata(session_id, file_hash)
        if not meta:
            raise HTTPException(status_code=404, detail="Database not found")

        active_db = deps.redis_client.get_active_database(session_id)
        is_active = (active_db == file_hash)

        if deps.redis_client.delete_uploaded_file(session_id, file_hash):
            if is_active:
                deps.redis_client.delete_active_database(session_id)
                deps.redis_client.clear_schema_suggestions(session_id)
                default_db = getattr(settings, 'database_url', deps.active_database_path)
                deps.refresh_database_schema(default_db, session_id=session_id)

            return {
                "success": True,
                "message": "Database deleted",
                "was_active": is_active
            }
        else:
            raise HTTPException(status_code=500, detail="Failed to delete database")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to delete database: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/database/info")
async def get_database_info(request_obj: Request):
    """Get metadata and table count for active database."""
    try:
        session_id = getattr(request_obj.state, 'session_id', None)
        schema_data = None
        db_name = "Default Database"

        if session_id:
            active_db_hash = deps.redis_client.get_active_database(session_id)
            if active_db_hash:
                meta = deps.redis_client.get_file_metadata(session_id, active_db_hash)
                if meta and "filename" in meta:
                    db_name = meta["filename"]

            with deps.get_session_db_context(session_id) as ctx:
                if ctx.is_temp:
                    temp_sm = ctx.register(SchemaManager(ctx.db_url, load_embeddings=False))
                    schema_data = temp_sm.get_schema()

        if not schema_data:
            if deps.schema_manager:
                schema_data = deps.schema_manager.get_schema()

        if not schema_data:
            return {"database_name": db_name, "tables_count": 0, "tables": [], "total_rows": 0}

        return {
            "database_name": db_name,
            "tables_count": len(schema_data.tables),
            "tables": [t.name for t in schema_data.tables],
            "total_rows": sum(t.row_count for t in schema_data.tables)
        }
    except Exception as e:
        return {"error": str(e)}
