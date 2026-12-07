"""FastAPI application entry point for NL2SQL Enterprise.
Clean modular architecture with Friction-standard lifespan, middlewares, and routers.
"""
import os
import sys
import asyncio
import logging
import aiosqlite
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.config import settings
import app.api.deps as deps
from app.api.routes import api_router
from app.middleware.timing import RequestIdMiddleware, timing_middleware
from app.middleware.metrics import metrics_middleware
from app.middleware.session import session_middleware
from app.middleware.error_handler import error_handler_middleware
from app.rag.embedding_service import get_embedding_service
from app.services.schema_manager import SchemaManager
from app.rag.vector_store import VectorStore
from app.ai.agents import SQLQueryAgent
from app.services.sql_validator import SQLValidator
from app.services.safe_executor import SafeExecutor
from app.services.schema_analyzer import SchemaAnalyzer
from app.ai.query_detector import QueryDetector
from app.services.response_validator import ResponseValidator
from app.utils.logging_config import setup_logging

logger = setup_logging(settings.log_level)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Fast non-blocking startup and graceful shutdown context manager."""
    logger.info(f"🚀 Starting {settings.app_name} v{settings.app_version}")
    logger.info(f"Primary Model: {settings.groq_model} | Specialist: {settings.ai_model}")
    logger.info(f"Embedding Provider: {settings.rag_embedding_provider}")

    # 1. Initialize DB components
    db_url = deps.active_database_path
    logger.info(f"Connecting to database URL: {db_url}")

    # 2. Embedding service (instant 0ms deterministic or lazy local HF)
    embedding_svc = get_embedding_service()

    # 3. Schema Manager & Vector Store & 6-Stage CRAG Knowledge Engine
    deps.schema_manager = SchemaManager(db_url, load_embeddings=False)
    deps.schema_manager.embeddings = embedding_svc
    deps.vector_store = VectorStore(embedding_svc)

    from app.rag.pipeline import NL2SQLCRAGPipeline
    deps.crag_pipeline = NL2SQLCRAGPipeline(embedding_svc)

    # 4. Asynchronous or eager schema ingestion into vector store and CRAG pipeline
    async def warmup_schema():
        try:
            schema_data = deps.schema_manager.get_schema()
            deps.vector_store.ingest_schema(schema_data)
            deps.crag_pipeline.index_schema(schema_data)
            logger.info("✅ 6-Stage CRAG Knowledge Engine & Vector Store initialized with schema")
        except Exception as e:
            logger.warning(f"⚠️ Initial schema ingestion notice: {e}")

    if settings.eager_warmup_in_background:
        asyncio.create_task(warmup_schema())
    else:
        await warmup_schema()

    # 5. Multi-Model AI Multiplexer, SQL Critic & Streaming Orchestrator
    from app.ai.client import get_genai_client
    from app.ai.sql_critic import SQLCritic
    from app.ai.stream_orchestrator import get_stream_orchestrator
    deps.genai_client = get_genai_client()
    deps.sql_critic = SQLCritic(deps.genai_client)
    deps.stream_orchestrator = get_stream_orchestrator()

    # 6. Legacy SQL Agent, Validator, Executor, Analyzer (Backward Compatibility)
    model_name = settings.ai_model
    deps.agent = SQLQueryAgent(
        database_url=db_url,
        model=model_name,
        temperature=0.1,
        max_iterations=settings.max_agent_iterations
    )

    deps.validator = SQLValidator(deps.agent.llm, deps.schema_manager)
    deps.schema_analyzer = SchemaAnalyzer(deps.agent.llm)
    deps.query_detector = QueryDetector(schema_manager=deps.schema_manager, data_profiler=None)
    deps.response_validator = ResponseValidator(db_path=db_url, data_profiler=None)
    deps.agent.response_validator = deps.response_validator

    deps.executor = SafeExecutor(
        database_url=db_url,
        timeout_seconds=settings.query_timeout_seconds
    )
    deps.agent.sql_validator = deps.validator
    deps.agent.executor = deps.executor

    # 6. Initialize History DB
    deps.HISTORY_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        async with aiosqlite.connect(str(deps.HISTORY_DB_PATH)) as db:
            await db.execute("PRAGMA journal_mode=WAL;")
            await db.execute("PRAGMA busy_timeout=5000;")
            await db.execute('''
                CREATE TABLE IF NOT EXISTS query_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    natural_language TEXT NOT NULL,
                    sql TEXT,
                    row_count INTEGER,
                    execution_time_ms INTEGER,
                    success BOOLEAN,
                    error TEXT,
                    explanation TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            try:
                await db.execute('ALTER TABLE query_history ADD COLUMN explanation TEXT')
            except Exception:
                pass
            await db.commit()
        logger.info("✅ History DB initialized")
    except Exception as e:
        logger.warning(f"⚠️ History DB init notice: {e}")

    logger.info("⚡ NL2SQL API is ready to accept requests!")
    yield

    # Shutdown
    logger.info("🛑 Shutting down NL2SQL services...")
    if deps.executor and hasattr(deps.executor, 'engine'):
        deps.executor.engine.dispose()
    if deps.agent and hasattr(deps.agent, 'db') and hasattr(deps.agent.db, '_engine'):
        deps.agent.db._engine.dispose()
    if deps.schema_manager and hasattr(deps.schema_manager, 'engine'):
        deps.schema_manager.engine.dispose()
    logger.info("👋 All database engines disposed successfully.")


# Create FastAPI application
app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Enterprise Natural Language to SQL Generator with 6-Stage CRAG & Multi-Model Inference",
    lifespan=lifespan
)

# Register Middlewares
app.add_middleware(RequestIdMiddleware)
app.middleware("http")(timing_middleware)
app.middleware("http")(metrics_middleware)
app.middleware("http")(session_middleware)
app.middleware("http")(error_handler_middleware)

# Rate Limiter setup
app.state.limiter = deps.limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

# CORS setup
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins if isinstance(settings.cors_origins, list) else [settings.cors_origins],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount Routers under both /api (legacy frontend compatible) and /api/v1 (enterprise)
app.include_router(api_router, prefix="/api")
app.include_router(api_router, prefix="/api/v1")


@app.get("/", tags=["Root"])
async def root():
    """Root metadata endpoint."""
    return {
        "app": settings.app_name,
        "version": settings.app_version,
        "docs_url": "/docs",
        "api_v1_prefix": "/api/v1",
        "legacy_api_prefix": "/api"
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=True)
