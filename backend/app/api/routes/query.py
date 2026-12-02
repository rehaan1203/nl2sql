"""Query routing for natural language to SQL execution and manual execution."""
import os
import gc
import tempfile
import logging
from typing import Optional
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import app.api.deps as deps
from app.config import settings
from app.models.api_models import QueryRequest, QueryResponse, ValidationResponse
from app.models.errors import NL2SQLError
from app.ai.agents import SQLQueryAgent
from app.services.safe_executor import SafeExecutor
from app.services.sql_validator import SQLValidator
from app.services.schema_manager import SchemaManager

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Query"])


class ExecuteSqlRequest(BaseModel):
    sql: str
    natural_language: Optional[str] = None


@router.post("/query", response_model=QueryResponse)
async def run_query(request: Request, body: QueryRequest):
    """
    Execute a natural language query.
    Supports both read (SELECT) and write (INSERT, UPDATE, DELETE) operations.
    """
    try:
        session_id = getattr(request.state, "session_id", "default_session")

        # 1. Rate limiting check
        if not deps.redis_client.check_rate_limit(session_id, limit=10, window=60):
            raise HTTPException(status_code=429, detail="Rate limit exceeded. Please wait.")

        # 2. Check cache (only for SELECT queries)
        current_agent = deps.agent
        if not current_agent:
            raise HTTPException(status_code=503, detail="SQL Agent is initializing.")

        operation_type = current_agent._detect_operation_type(body.natural_language)
        if operation_type == "SELECT":
            cached_result = deps.redis_client.get_cached_query(body.natural_language)
            if cached_result:
                logger.info(f"💾 Returning cached result for: {body.natural_language[:50]}...")
                return QueryResponse(**cached_result)

        # 2.5 Query Detection & Auto Switch
        current_table = body.current_table
        auto_switched = False
        previous_table = None

        if current_table and deps.query_detector and not body.force_current_table:
            query_scope = deps.query_detector.detect_query_scope(body.natural_language, current_table)

            if query_scope.get("needs_multi_table", False) and not query_scope.get("can_answer_with_current", True):
                if body.auto_switch and query_scope.get("can_auto_switch", False):
                    suggested = query_scope.get("suggested_tables", [])
                    if suggested:
                        previous_table = current_table
                        current_table = suggested[0]
                        body.current_table = current_table
                        auto_switched = True
                else:
                    return QueryResponse(
                        sql="", data=[], columns=[], row_count=0, execution_time_ms=0,
                        explanation="", success=False, error="This question requires data from multiple tables.",
                        error_type="cross_table_query", suggested_tables=query_scope.get("suggested_tables", []),
                        current_table=current_table, can_auto_switch=query_scope.get("can_auto_switch", False),
                        auto_switch_message=query_scope.get("auto_switch_message", ""), requires_confirmation=True
                    )

        # 3. Handle Active Database Override
        context = deps.redis_client.get_conversation_context(session_id)
        active_db_hash = deps.redis_client.get_active_database(session_id)
        relevant_tables = []
        temp_db_path = None

        try:
            if active_db_hash:
                file_data = deps.redis_client.get_uploaded_file(session_id, active_db_hash)
                if file_data:
                    f = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
                    f.write(file_data)
                    f.close()
                    temp_db_path = f.name
                    safe_path = temp_db_path.replace('\\', '/')
                    temp_db_url = f"sqlite:///{safe_path}"

                    current_agent = SQLQueryAgent(
                        database_url=temp_db_url,
                        model=settings.ai_model,
                        temperature=0.1,
                        max_iterations=settings.max_agent_iterations
                    )
                    temp_executor = SafeExecutor(
                        database_url=temp_db_url,
                        timeout_seconds=settings.query_timeout_seconds
                    )
                    temp_schema_manager = SchemaManager(temp_db_url, load_embeddings=False)
                    temp_validator = SQLValidator(current_agent.llm, temp_schema_manager)

                    current_agent.executor = temp_executor
                    current_agent.sql_validator = temp_validator

                    schema_data = temp_schema_manager.get_schema()
                    relevant_tables = [t.name for t in schema_data.tables]
                    logger.info(f"📚 Using active db tables: {relevant_tables}")

            if not active_db_hash or not relevant_tables:
                if deps.vector_store:
                    relevant_tables = deps.vector_store.search(body.natural_language, top_k=5)
                logger.info(f"📚 Found relevant tables via vector search: {relevant_tables}")

            if current_table:
                context = f"{context if context else ''}\n\nIMPORTANT: Focus on the '{current_table}' table for your query."

            if 'temp_schema_manager' in locals():
                temp_schema_manager.session_id = session_id
                temp_schema_manager.set_current_table(current_table)
            elif deps.schema_manager:
                deps.schema_manager.session_id = session_id
                deps.schema_manager.set_current_table(current_table)

            # 4. Run query with context
            result = current_agent.query(
                natural_language=body.natural_language,
                relevant_tables=relevant_tables,
                context=context
            )

            # 7. Check if operation was successful
            if not result.get("success", False):
                error_msg = result.get("error", "Unknown error")
                logger.warning(f"⚠️ Operation failed but returning gracefully: {error_msg}")

            response_data = {
                "sql": result.get("sql", ""),
                "data": result.get("data", []),
                "columns": result.get("columns", []),
                "row_count": result.get("row_count", 0),
                "affected_rows": result.get("affected_rows", 0),
                "execution_time_ms": result.get("execution_time_ms", 0),
                "explanation": result.get("error", "Execution failed") if not result.get("success", True) else result.get("explanation", ""),
                "operation_type": result.get("operation_type", "SELECT"),
                "success": result.get("success", True),
                "error": result.get("error", None) if not result.get("success", True) else None,
                "message": result.get("message", ""),
                "session_id": session_id,
                "refreshed_data": result.get("refreshed_data", None),
                "refreshed_count": result.get("refreshed_count", 0),
                "affected_table": result.get("affected_table", None),
                "presentation_mode": result.get("presentation_mode", "data_viz"),
                "auto_switched": auto_switched,
                "previous_table": previous_table,
                "current_table": current_table,
                "validation": result.get("validation", None)
            }

            response = QueryResponse(**response_data)

            # 9. Cache results (only for SELECT queries)
            if result.get("operation_type") == "SELECT" and result.get("success"):
                deps.redis_client.cache_query_result(body.natural_language, response.dict())

            # 10. Add to conversation history
            if not deps.redis_client.get_session_meta(session_id):
                deps.redis_client.create_conversation(session_id, f"{current_table or 'Query'}: {body.natural_language[:30]}")
            deps.redis_client.add_to_conversation(session_id, body.natural_language, response.dict())

            # 11. Write operations: invalidate cache and refresh suggestions
            mutating_ops = {"INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP", "TRUNCATE", "RENAME"}
            if (result.get("operation_type") in mutating_ops or result.get("category") == "DDL") and result.get("success"):
                deps.redis_client.invalidate_all_cache()
                deps.redis_client.clear_schema_suggestions(session_id)
                if temp_db_path:
                    with open(temp_db_path, 'rb') as f:
                        modified_data = f.read()
                    deps.redis_client.update_active_database(session_id, modified_data)
                if deps.crag_pipeline and hasattr(deps.crag_pipeline, 'semantic_cache'):
                    deps.crag_pipeline.semantic_cache.invalidate_db(active_db_hash or "default")
                logger.info(f"🔄 Cache invalidated after {result.get('operation_type')} operation")

            return response

        finally:
            if temp_db_path and os.path.exists(temp_db_path):
                try:
                    if 'current_agent' in locals() and hasattr(current_agent, 'db') and hasattr(current_agent.db, '_engine'):
                        current_agent.db._engine.dispose()
                    if 'temp_executor' in locals() and hasattr(temp_executor, 'engine'):
                        temp_executor.engine.dispose()
                    if 'temp_schema_manager' in locals() and hasattr(temp_schema_manager, 'engine'):
                        temp_schema_manager.engine.dispose()
                        if hasattr(temp_schema_manager, 'db') and hasattr(temp_schema_manager.db, '_engine'):
                            temp_schema_manager.db._engine.dispose()
                    gc.collect()
                    os.unlink(temp_db_path)
                except Exception as e:
                    logger.warning(f"Could not delete temp db file {temp_db_path}: {e}")

    except NL2SQLError as e:
        return JSONResponse(status_code=400, content=e.to_dict())
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"❌ Query failed: {e}")
        return JSONResponse(
            status_code=500,
            content={
                "success": False,
                "error": str(e),
                "error_type": "server_error",
                "suggested_action": "Please try again or contact support."
            }
        )


@router.post("/query/execute")
async def execute_sql(request_obj: Request, request: ExecuteSqlRequest):
    """Execute raw SQL safely (for history restoration or manual editing)."""
    session_id = getattr(request_obj.state, 'session_id', None)
    current_executor = deps.executor
    temp_db_path = None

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
                    temp_db_url = f"sqlite:///{safe_path}"
                    current_executor = SafeExecutor(
                        database_url=temp_db_url,
                        timeout_seconds=int(os.getenv("QUERY_TIMEOUT_SECONDS", 5))
                    )

        if not current_executor:
            raise HTTPException(status_code=503, detail="Executor not available")

        sql_upper = request.sql.strip().upper()
        operation_type = "SELECT"
        if sql_upper.startswith("INSERT"): operation_type = "INSERT"
        elif sql_upper.startswith("UPDATE"): operation_type = "UPDATE"
        elif sql_upper.startswith("DELETE"): operation_type = "DELETE"
        elif sql_upper.startswith("CREATE"): operation_type = "CREATE"
        elif sql_upper.startswith("DROP"): operation_type = "DROP"
        elif sql_upper.startswith("ALTER"): operation_type = "ALTER"

        category = "DDL" if operation_type in ["CREATE", "DROP", "ALTER"] else "DML"
        execution_result = current_executor.execute(request.sql, category=category, operation_type=operation_type)

        if not execution_result.get("success", False):
            raise HTTPException(status_code=400, detail=execution_result.get("error", "Query execution failed"))

        explanation = "Manually executed SQL query."
        operation_type = execution_result.get("operation_type", operation_type)
        try:
            if deps.agent and deps.agent.llm:
                nl = request.natural_language if request.natural_language else "User manually edited and executed this SQL query."
                explanation = deps.agent._generate_explanation(request.sql, nl, operation_type)
        except Exception as e:
            logger.warning(f"Failed to generate explanation for executed SQL: {e}")

        mutating_ops = {"INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP", "TRUNCATE", "RENAME"}
        if (operation_type in mutating_ops or category == "DDL") and temp_db_path and session_id and active_db_hash:
            with open(temp_db_path, 'rb') as f:
                modified_data = f.read()
            deps.redis_client.update_active_database(session_id, modified_data)
            deps.redis_client.invalidate_all_cache()
            deps.redis_client.clear_schema_suggestions(session_id)
            if deps.crag_pipeline and hasattr(deps.crag_pipeline, 'semantic_cache'):
                deps.crag_pipeline.semantic_cache.invalidate_db(active_db_hash)

        return {
            "sql": request.sql,
            "data": execution_result.get("data", []),
            "columns": execution_result.get("columns", []),
            "row_count": execution_result.get("row_count", 0),
            "execution_time_ms": execution_result.get("execution_time_ms", 0),
            "explanation": explanation,
            "operation_type": operation_type,
            "success": True,
            "message": execution_result.get("message", "")
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Execution failed: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        if temp_db_path and os.path.exists(temp_db_path):
            try:
                if hasattr(current_executor, 'engine'):
                    current_executor.engine.dispose()
                gc.collect()
                os.unlink(temp_db_path)
            except Exception as e:
                logger.warning(f"Could not delete temp db file {temp_db_path}: {e}")


@router.post("/query/validate", response_model=ValidationResponse)
async def validate_query(sql: str):
    """Validate SQL query before execution."""
    if not deps.validator:
        raise HTTPException(status_code=503, detail="Validator not initialized")
    result = deps.validator.validate_sql(sql)
    return ValidationResponse(
        valid=result.get("valid", False),
        errors=result.get("errors", []),
        warnings=result.get("warnings", []),
        suggested_fix=result.get("suggested_fix")
    )
