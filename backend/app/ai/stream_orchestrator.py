"""Real-Time SSE Streaming Orchestrator with Neural CRAG Milestones.

Implements the Enterprise-Grade Server-Sent Events (SSE) streaming engine.
Yields real-time milestones as each stage of the 6-stage CRAG knowledge engine,
multi-model AI generation, two-tier SQL Critic, and database execution completes.
"""
import time
import re
import json
import asyncio
import inspect
import logging
from typing import AsyncGenerator, Optional, Dict, Any, List

import app.api.deps as deps
from app.rag.models import CRAGGradeStatus, CompressedSchemaContext
from app.ai.client import extract_sql_code
from app.prompts import (
    SYSTEM_SQL_GENERATOR,
    build_sql_generation_prompt,
    build_explanation_prompt,
)
from app.services.safe_executor import SafeExecutor
from app.utils.token_tracker import token_tracker

logger = logging.getLogger(__name__)


def format_sse(event: str, data: Any) -> str:
    """Format an event and payload into standard Server-Sent Events text."""
    if isinstance(data, (dict, list)):
        payload = json.dumps(data, default=str)
    else:
        payload = str(data)
    return f"event: {event}\ndata: {payload}\n\n"


async def _invoke_client_generate(client, prompt: str, **kwargs) -> str:
    """Safely invoke client.generate whether it is an async coroutine (e.g. AsyncMock in tests)
    or a synchronous network method (offloaded to thread pool to avoid blocking the event loop).
    """
    if inspect.iscoroutinefunction(client.generate):
        return await client.generate(prompt, **kwargs)
    return await asyncio.to_thread(client.generate, prompt, **kwargs)


class StreamOrchestrator:
    """Orchestrates end-to-end natural language to SQL execution over real-time SSE stream."""

    def __init__(
        self,
        crag_pipeline=None,
        genai_client=None,
        sql_critic=None,
        executor=None,
        schema_manager=None,
    ):
        self._crag_pipeline = crag_pipeline
        self._genai_client = genai_client
        self._sql_critic = sql_critic
        self._executor = executor
        self._schema_manager = schema_manager

    @property
    def crag_pipeline(self):
        return self._crag_pipeline or deps.crag_pipeline

    @property
    def genai_client(self):
        return self._genai_client or deps.genai_client

    @property
    def sql_critic(self):
        return self._sql_critic or deps.sql_critic

    @property
    def executor(self):
        return self._executor or deps.executor

    @property
    def schema_manager(self):
        return self._schema_manager or deps.schema_manager

    async def stream_query(
        self,
        natural_language: str,
        session_id: str = "default_session",
        current_table: Optional[str] = None,
        database_url: Optional[str] = None,
        db_context: str = "default",
        temperature: float = 0.1,
    ) -> AsyncGenerator[str, None]:
        """
        Asynchronously yield real-time SSE milestones for natural language query execution.
        """
        t_start = time.time()
        pipeline = self.crag_pipeline
        client = self.genai_client
        critic = self.sql_critic
        db_url = database_url or deps.active_database_path
        exec_instance = SafeExecutor(db_url) if database_url else self.executor

        # 0. Start event & Keepalive Ping
        yield format_sse("start", {
            "query": natural_language,
            "session_id": session_id,
            "timestamp": t_start
        })
        yield ": ping\n\n"
        await asyncio.sleep(0)

        # -1. Negative-Flow Input & Empty-DB Guard (0 tokens spent)
        cleaned_nl = (natural_language or "").strip()
        if len(cleaned_nl) < 2:
            yield format_sse("error", {
                "phase": "input_validation",
                "error_type": "invalid_input",
                "error": "Please enter a valid natural language question (at least 2 characters).",
                "recoverable": True,
            })
            yield format_sse("done", {"status": "rejected", "total_duration_ms": int((time.time() - t_start) * 1000)})
            return

        if len(cleaned_nl) > 1000:
            yield format_sse("error", {
                "phase": "input_validation",
                "error_type": "invalid_input",
                "error": "Query is too long (maximum 1000 characters). Please shorten your question.",
                "recoverable": True,
            })
            yield format_sse("done", {"status": "rejected", "total_duration_ms": int((time.time() - t_start) * 1000)})
            return

        if not re.search(r"[a-zA-Z]{2,}", cleaned_nl):
            yield format_sse("error", {
                "phase": "input_validation",
                "error_type": "invalid_input",
                "error": "Could not understand the query. Please ask a clear question about your database.",
                "recoverable": True,
            })
            yield format_sse("done", {"status": "rejected", "total_duration_ms": int((time.time() - t_start) * 1000)})
            return

        if pipeline and hasattr(pipeline, "schema_data") and pipeline.schema_data is not None:
            if not getattr(pipeline.schema_data, "tables", None):
                yield format_sse("error", {
                    "phase": "schema_check",
                    "error_type": "empty_database",
                    "error": "The active database has no tables. Please upload a valid SQLite database or create a table first.",
                    "recoverable": True,
                })
                yield format_sse("done", {"status": "rejected", "total_duration_ms": int((time.time() - t_start) * 1000)})
                return

        try:
            # 1. Milestone: Semantic Vector Cache Lookup (< 5ms)
            t_cache = time.time()
            cached_entry = pipeline.semantic_cache.get(natural_language, db_context=db_context) if pipeline else None
            cache_elapsed_ms = int((time.time() - t_cache) * 1000)

            if cached_entry:
                yield format_sse("milestone", {
                    "step": "cache_check",
                    "status": "hit",
                    "similarity": round(cached_entry.similarity, 4),
                    "sql": cached_entry.sql,
                    "elapsed_ms": cache_elapsed_ms,
                    "label": "Semantic Vector Cache Hit"
                })
                await asyncio.sleep(0)

                # Execute cached SQL
                t_exec = time.time()
                exec_result = exec_instance.execute(cached_entry.sql)
                exec_elapsed_ms = int((time.time() - t_exec) * 1000)

                yield format_sse("milestone", {
                    "step": "execution_complete",
                    "status": "completed",
                    "row_count": exec_result.get("row_count", 0),
                    "elapsed_ms": exec_elapsed_ms,
                    "label": "Instant Database Execution"
                })
                await asyncio.sleep(0)

                yield format_sse("result", {
                    "success": exec_result.get("success", True),
                    "sql": cached_entry.sql,
                    "columns": exec_result.get("columns", []),
                    "data": exec_result.get("data", []),
                    "row_count": exec_result.get("row_count", 0),
                    "execution_time_ms": exec_elapsed_ms,
                    "explanation": "Result served from sub-5ms Semantic Vector Cache.",
                    "cache_hit": True,
                    "auto_fix_applied": False
                })

                total_ms = int((time.time() - t_start) * 1000)
                yield format_sse("done", {
                    "status": "completed",
                    "total_duration_ms": total_ms,
                    "cache_hit": True
                })
                return

            yield format_sse("milestone", {
                "step": "cache_check",
                "status": "miss",
                "elapsed_ms": cache_elapsed_ms,
                "label": "Cache Miss - Initiating 6-Stage CRAG Pipeline"
            })
            await asyncio.sleep(0)

            # 2. Milestone: HySE Query Expansion (Stage 1)
            t_hyse = time.time()
            expanded_query = pipeline.hyse.expand_query(natural_language) if pipeline else natural_language
            hyse_elapsed_ms = int((time.time() - t_hyse) * 1000)

            yield format_sse("milestone", {
                "step": "hyse_expand",
                "status": "completed",
                "expanded_query": expanded_query,
                "elapsed_ms": hyse_elapsed_ms,
                "label": "Stage 1: HySE Hypothetical Schema Expansion"
            })
            await asyncio.sleep(0)

            # 3. Milestone: Hybrid Schema Retrieval (Stage 2: BM25 + Dense RRF)
            t_retrieval = time.time()
            retrieved_chunks = pipeline.retriever.retrieve(expanded_query, top_k=15) if pipeline else []
            candidate_tables: List[str] = []
            if current_table and pipeline and current_table in pipeline.tables_data:
                candidate_tables.append(current_table)

            for rc in retrieved_chunks:
                t = rc.chunk.table_name
                if t not in candidate_tables and pipeline and t in pipeline.tables_data:
                    candidate_tables.append(t)

            if not candidate_tables and pipeline and pipeline.tables_data:
                candidate_tables = list(pipeline.tables_data.keys())[:2]

            retrieval_elapsed_ms = int((time.time() - t_retrieval) * 1000)
            yield format_sse("milestone", {
                "step": "schema_retrieve",
                "status": "completed",
                "candidate_tables": candidate_tables,
                "chunks_retrieved": len(retrieved_chunks),
                "elapsed_ms": retrieval_elapsed_ms,
                "label": "Stage 2: Hybrid BM25 + Dense RRF Retrieval"
            })
            await asyncio.sleep(0)

            # 4. Milestone: SchemaGraph DAG Foreign Key Resolution (Stage 3)
            t_graph = time.time()
            join_path = pipeline.graph.resolve_multi_table_joins(candidate_tables) if pipeline else None
            final_tables = join_path.tables if join_path else candidate_tables
            join_edges_count = len(join_path.edges) if join_path else 0
            graph_elapsed_ms = int((time.time() - t_graph) * 1000)

            yield format_sse("milestone", {
                "step": "join_resolve",
                "status": "completed",
                "resolved_tables": final_tables,
                "join_edges_discovered": join_edges_count,
                "elapsed_ms": graph_elapsed_ms,
                "label": "Stage 3: SchemaGraph DAG Foreign-Key Join Resolution"
            })
            await asyncio.sleep(0)

            # 5. Milestone: Contextual Schema Compression (Stage 4)
            t_comp = time.time()
            if pipeline:
                compressed_context = pipeline.compressor.compress(
                    query=natural_language,
                    tables_data=pipeline.tables_data,
                    join_path=join_path,
                    max_tables=6
                )
            else:
                compressed_context = CompressedSchemaContext(
                    tables=final_tables,
                    columns_by_table={},
                    schema_prompt_text="-- Default Schema"
                )
            comp_elapsed_ms = int((time.time() - t_comp) * 1000)

            yield format_sse("milestone", {
                "step": "context_compress",
                "status": "completed",
                "tables_retained": compressed_context.tables,
                "columns_count": sum(len(c) for c in compressed_context.columns_by_table.values()),
                "elapsed_ms": comp_elapsed_ms,
                "label": "Stage 4: Contextual Pruning & Categorical Sample Value Injection"
            })
            await asyncio.sleep(0)

            # 6. Milestone: CRAG Confidence Grading (Stage 5)
            t_eval = time.time()
            if pipeline:
                crag_grade = pipeline.evaluator.evaluate(
                    query=natural_language,
                    retrieved_tables=final_tables,
                    retrieved_columns=compressed_context.columns_by_table,
                    graph_store=pipeline.graph
                )
            else:
                from app.rag.models import CRAGEvaluationResult
                crag_grade = CRAGEvaluationResult(
                    grade=CRAGGradeStatus.CORRECT,
                    confidence=0.95,
                    reasoning="Default heuristic grade"
                )
            eval_elapsed_ms = int((time.time() - t_eval) * 1000)

            yield format_sse("milestone", {
                "step": "crag_evaluate",
                "status": "completed",
                "grade": crag_grade.status.value if hasattr(crag_grade, 'status') else getattr(crag_grade, 'grade', CRAGGradeStatus.CORRECT).value,
                "confidence": round(getattr(crag_grade, 'confidence_score', getattr(crag_grade, 'confidence', 1.0)), 3),
                "reasoning": crag_grade.reasoning,
                "elapsed_ms": eval_elapsed_ms,
                "label": "Stage 5: Corrective RAG Confidence Evaluation"
            })
            await asyncio.sleep(0)

            # 7. Milestone: Multi-Model SQL Generation (Groq / Mistral)
            t_gen = time.time()
            yield format_sse("milestone", {
                "step": "sql_generate",
                "status": "started",
                "model_tier": "primary",
                "model": getattr(client, "primary_model", "llama-3.3-70b-versatile"),
                "label": "Generating SQL via Primary Sub-Second LLM"
            })
            yield ": ping\n\n"
            await asyncio.sleep(0)

            system_prompt = SYSTEM_SQL_GENERATOR
            generation_prompt = build_sql_generation_prompt(
                natural_language=natural_language,
                schema_context=compressed_context.schema_prompt_text,
                dialect="SQLite"
            )

            raw_sql_response = await _invoke_client_generate(
                client,
                prompt=generation_prompt,
                system_prompt=system_prompt,
                model_tier="primary",
                temperature=temperature
            )
            candidate_sql = extract_sql_code(raw_sql_response)
            gen_elapsed_ms = int((time.time() - t_gen) * 1000)

            yield format_sse("milestone", {
                "step": "sql_generate",
                "status": "completed",
                "raw_sql": candidate_sql,
                "elapsed_ms": gen_elapsed_ms,
                "label": "SQL Generation Completed"
            })
            await asyncio.sleep(0)

            # 8. Milestone: Two-Tier SQL Critic & Self-Healing Loop
            t_critic = time.time()
            yield format_sse("milestone", {
                "step": "critic_validate",
                "status": "started",
                "tier": "ast_and_explain_query_plan",
                "label": "Validating SQL AST Safety & EXPLAIN Pre-Flight Dry-Run"
            })
            await asyncio.sleep(0)

            val_result = critic.validate_and_heal(
                natural_language=natural_language,
                sql=candidate_sql,
                schema_prompt_text=compressed_context.schema_prompt_text,
                db_path_or_url=db_url,
                allow_writes=False,
                dialect="SQLite"
            )
            critic_elapsed_ms = int((time.time() - t_critic) * 1000)

            if not val_result.valid:
                yield format_sse("error", {
                    "phase": "critic_validation",
                    "error": val_result.error or "SQL rejected by security or schema critic",
                    "sql": candidate_sql,
                    "recoverable": False
                })
                yield format_sse("done", {
                    "status": "failed",
                    "total_duration_ms": int((time.time() - t_start) * 1000)
                })
                return

            yield format_sse("milestone", {
                "step": "critic_validate",
                "status": "completed",
                "valid": True,
                "auto_fix_applied": val_result.auto_fix_applied,
                "verified_sql": val_result.sql,
                "elapsed_ms": critic_elapsed_ms,
                "label": "Two-Tier Critic Passed" + (" (Auto-Healed)" if val_result.auto_fix_applied else "")
            })
            await asyncio.sleep(0)

            # 9. Milestone: Database Execution
            t_exec = time.time()
            exec_result = exec_instance.execute(val_result.sql)
            exec_elapsed_ms = int((time.time() - t_exec) * 1000)

            if not exec_result.get("success", False):
                yield format_sse("error", {
                    "phase": "database_execution",
                    "error": exec_result.get("error", "Execution failed"),
                    "sql": val_result.sql,
                    "recoverable": False
                })
                yield format_sse("done", {
                    "status": "failed",
                    "total_duration_ms": int((time.time() - t_start) * 1000)
                })
                return

            yield format_sse("milestone", {
                "step": "execution_complete",
                "status": "completed",
                "row_count": exec_result.get("row_count", 0),
                "execution_time_ms": exec_result.get("execution_time_ms", exec_elapsed_ms),
                "label": "Database Execution Succeeded"
            })
            await asyncio.sleep(0)

            # Save successful query to Stage 6 Semantic Vector Cache
            if pipeline and val_result.valid:
                pipeline.semantic_cache.set(
                    query=natural_language,
                    sql=val_result.sql,
                    tables=final_tables,
                    db_context=db_context
                )

            # 10. Generate Business Explanation
            t_expl = time.time()
            explanation_prompt = build_explanation_prompt(
                natural_language=natural_language,
                sql=val_result.sql,
                data=exec_result.get("data", [])[:5],
                row_count=exec_result.get("row_count", 0)
            )
            explanation = await _invoke_client_generate(
                client,
                prompt=explanation_prompt,
                model_tier="primary",
                temperature=0.2
            )

            # 11. Final Results Event
            yield format_sse("result", {
                "success": True,
                "sql": val_result.sql,
                "columns": exec_result.get("columns", []),
                "data": exec_result.get("data", []),
                "row_count": exec_result.get("row_count", 0),
                "execution_time_ms": exec_result.get("execution_time_ms", exec_elapsed_ms),
                "explanation": explanation,
                "cache_hit": False,
                "auto_fix_applied": val_result.auto_fix_applied,
                "tables_used": final_tables
            })
            await asyncio.sleep(0)

            # 12. Done Event
            total_duration_ms = int((time.time() - t_start) * 1000)
            yield format_sse("done", {
                "status": "completed",
                "total_duration_ms": total_duration_ms,
                "cache_hit": False,
                "token_usage": token_tracker.get_stats(),
            })

        except Exception as e:
            logger.exception(f"Unexpected error during streaming pipeline: {e}")
            yield format_sse("error", {
                "phase": "orchestrator",
                "error": str(e),
                "recoverable": False
            })
            yield format_sse("done", {
                "status": "failed",
                "total_duration_ms": int((time.time() - t_start) * 1000)
            })
        finally:
            if database_url and hasattr(exec_instance, 'engine') and exec_instance.engine:
                try:
                    exec_instance.engine.dispose()
                except Exception:
                    pass


_default_orchestrator: Optional[StreamOrchestrator] = None


def get_stream_orchestrator() -> StreamOrchestrator:
    """Singleton getter for StreamOrchestrator."""
    global _default_orchestrator
    if _default_orchestrator is None:
        _default_orchestrator = StreamOrchestrator()
    return _default_orchestrator
