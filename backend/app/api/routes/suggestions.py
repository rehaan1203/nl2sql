"""Table-specific natural language suggestions routing."""
import os
import tempfile
import logging
from fastapi import APIRouter, Request, HTTPException

import app.api.deps as deps
from app.services.schema_manager import SchemaManager

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Suggestions"])


@router.get("/suggestions")
async def get_suggestions(request_obj: Request, table_name: str = None, force_refresh: bool = False):
    """Get table-specific query suggestions."""
    try:
        session_id = getattr(request_obj.state, 'session_id', 'default_session')

        with deps.get_session_db_context(session_id) as ctx:
            schema_data = None
            if not table_name:
                if ctx.is_temp:
                    temp_sm = ctx.register(SchemaManager(ctx.db_url, load_embeddings=False))
                    schema_data = temp_sm.get_schema()
                elif deps.schema_manager:
                    schema_data = deps.schema_manager.get_schema()

                if not schema_data or not schema_data.tables:
                    return {
                        "suggestions": ["No tables found in the database"],
                        "source": "empty",
                        "count": 1
                    }
                table_name = schema_data.tables[0].name

            db_path = ctx.temp_path if ctx.is_temp else (deps.schema_manager.database_url if deps.schema_manager else deps.active_database_path)

            if deps.schema_analyzer:
                suggestions = deps.schema_analyzer.generate_table_suggestions(
                    table_name=table_name,
                    user_id=session_id,
                    force_refresh=force_refresh,
                    db_path=db_path,
                    redis_client=deps.redis_client
                )
            else:
                suggestions = [
                    f"Show me all records from {table_name}",
                    f"What is the total row count in {table_name}?",
                    f"Show a summary breakdown of {table_name}"
                ]

            return {
                "suggestions": suggestions,
                "source": "ai",
                "count": len(suggestions),
                "table_name": table_name
            }

    except Exception as e:
        logger.error(f"Failed to get suggestions: {e}")
        return {
            "suggestions": [
                f"Show me all data from the {table_name} table" if table_name else "Show me all data",
                "What is the total number of records?",
                "Show me a summary of the data"
            ],
            "source": "fallback",
            "count": 3,
            "table_name": table_name
        }


@router.post("/suggestions/regenerate")
async def regenerate_suggestions(request_obj: Request, table_name: str = None):
    """Force regenerate table-specific suggestions."""
    try:
        return await get_suggestions(request_obj, table_name=table_name, force_refresh=True)
    except Exception as e:
        logger.error(f"Failed to regenerate suggestions: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/suggestions/clear")
async def clear_suggestions(request_obj: Request):
    """Clear cached suggestions."""
    try:
        session_id = getattr(request_obj.state, 'session_id', 'default_session')
        deps.redis_client.clear_schema_suggestions(session_id)
        return {"success": True, "message": "Suggestions cache cleared"}
    except Exception as e:
        logger.error(f"Failed to clear suggestions: {e}")
        raise HTTPException(status_code=500, detail=str(e))
