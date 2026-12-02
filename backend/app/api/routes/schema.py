"""Schema inspection, table preview, and table management routing."""
import os
import gc
import tempfile
import logging
from fastapi import APIRouter, Request, HTTPException

import app.api.deps as deps
from app.models.api_models import SchemaResponse
from app.services.schema_manager import SchemaManager
from app.services.safe_executor import SafeExecutor

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Schema"])


@router.get("/schema", response_model=SchemaResponse)
async def get_schema(request_obj: Request):
    """Get complete database schema for current session or global active database."""
    try:
        session_id = getattr(request_obj.state, 'session_id', None)
        with deps.get_session_db_context(session_id) as ctx:
            if ctx.is_temp:
                temp_sm = ctx.register(SchemaManager(ctx.db_url, load_embeddings=False))
                return temp_sm.get_schema()

        if not deps.schema_manager:
            raise HTTPException(status_code=503, detail="Schema manager not initialized")
        return deps.schema_manager.get_schema()
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch schema: {str(e)}")


@router.get("/table/{table_name}/data")
async def get_table_data(table_name: str, request_obj: Request):
    """Get rows from a specific table for data preview."""
    try:
        session_id = getattr(request_obj.state, 'session_id', None)
        with deps.get_session_db_context(session_id) as ctx:
            temp_executor = ctx.register(SafeExecutor(ctx.db_url))
            query = f'SELECT * FROM "{table_name}" LIMIT 50'
            result = temp_executor.execute(query)

            if not result.get("success"):
                raise HTTPException(status_code=404, detail=f"Could not read table '{table_name}': {result.get('error')}")

            return {
                "table_name": table_name,
                "columns": result["columns"],
                "data": result["data"],
                "row_count": len(result["data"])
            }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to fetch table data: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to fetch table data: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/table/{table_name}")
async def delete_table(table_name: str, request_obj: Request):
    """Delete a specific table from the active database."""
    session_id = getattr(request_obj.state, 'session_id', None)
    temp_db_path = None
    active_db_hash = None
    db_url_to_use = deps.active_database_path
    temp_executor = None

    try:
        if session_id:
            active_db_hash = deps.redis_client.get_active_database(session_id)
            if active_db_hash:
                file_data = deps.redis_client.get_uploaded_file(session_id, active_db_hash)
                if file_data:
                    f = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
                    f.write(file_data)
                    f.close()
                    temp_db_path = f.name
                    safe_path = temp_db_path.replace('\\', '/')
                    db_url_to_use = f"sqlite:///{safe_path}"

        temp_executor = SafeExecutor(
            database_url=db_url_to_use,
            timeout_seconds=int(os.getenv("QUERY_TIMEOUT_SECONDS", 5))
        )

        query = f'DROP TABLE "{table_name}"'
        result = temp_executor.execute(query, category="DDL", operation_type="DROP")

        if not result.get("success"):
            raise HTTPException(status_code=400, detail=f"Failed to delete table '{table_name}': {result.get('error')}")

        if temp_db_path and session_id and active_db_hash:
            with open(temp_db_path, 'rb') as f:
                modified_data = f.read()
            deps.redis_client.update_active_database(session_id, modified_data)

        if session_id:
            deps.redis_client.invalidate_all_cache()
            deps.redis_client.clear_schema_suggestions(session_id)
            if deps.crag_pipeline and hasattr(deps.crag_pipeline, 'semantic_cache'):
                deps.crag_pipeline.semantic_cache.invalidate_tables([table_name])

        return {
            "success": True,
            "message": f"Table '{table_name}' deleted successfully"
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to delete table: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if temp_executor and hasattr(temp_executor, 'engine'):
            temp_executor.engine.dispose()
        if temp_db_path and os.path.exists(temp_db_path):
            try:
                gc.collect()
                os.unlink(temp_db_path)
            except Exception as e:
                logger.warning(f"Could not delete temp db file {temp_db_path}: {e}")


@router.post("/schema/preload")
async def preload_schema():
    """Preload schema into vector store."""
    try:
        if not deps.schema_manager or not deps.vector_store:
            raise HTTPException(status_code=503, detail="SchemaManager or VectorStore not initialized")
        schema_data = deps.schema_manager.get_schema()
        deps.vector_store.ingest_schema(schema_data)
        return {"status": "success", "message": "Schema preloaded into vector store"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Preload failed: {str(e)}")
