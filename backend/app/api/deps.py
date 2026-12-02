"""Shared dependencies and context helpers for NL2SQL API."""
import os
import gc
import time
import tempfile
import logging
from typing import Optional, Tuple, Generator, Any, List
from contextlib import contextmanager
from pathlib import Path
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import settings, BACKEND_DIR
from app.services.redis_client import RedisClient
from app.services.schema_manager import SchemaManager
from app.rag.vector_store import VectorStore
from app.ai.agents import SQLQueryAgent
from app.services.sql_validator import SQLValidator
from app.services.safe_executor import SafeExecutor
from app.services.schema_analyzer import SchemaAnalyzer
from app.ai.query_detector import QueryDetector
from app.services.response_validator import ResponseValidator
from app.rag.embedding_service import get_embedding_service

logger = logging.getLogger(__name__)

# Singletons
limiter = Limiter(key_func=get_remote_address)
redis_client = RedisClient()

# Global database state
active_database_path = settings.database_url
HISTORY_DB_PATH = BACKEND_DIR / "database" / "history.db"
UPLOAD_DIR = Path(settings.upload_dir)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Shared component instances
schema_manager: Optional[SchemaManager] = None
vector_store: Optional[VectorStore] = None
crag_pipeline: Optional[Any] = None
genai_client: Optional[Any] = None
sql_critic: Optional[Any] = None
stream_orchestrator: Optional[Any] = None
agent: Optional[SQLQueryAgent] = None
validator: Optional[SQLValidator] = None
executor: Optional[SafeExecutor] = None
schema_analyzer: Optional[SchemaAnalyzer] = None
query_detector: Optional[QueryDetector] = None
response_validator: Optional[ResponseValidator] = None


def get_redis_client() -> RedisClient:
    return redis_client


def get_limiter() -> Limiter:
    return limiter


class SessionDBContext:
    """Manages session database URL and cleans up temporary SQLite files and engines safely on Windows."""
    def __init__(self, db_url: str, is_temp: bool, temp_path: Optional[str]):
        self.db_url = db_url
        self.is_temp = is_temp
        self.temp_path = temp_path
        self._resources: List[Any] = []

    def register(self, resource: Any) -> Any:
        """Register an engine, SchemaManager, or SafeExecutor to be disposed before file deletion."""
        if resource is not None:
            self._resources.append(resource)
        return resource

    def dispose_all(self):
        for res in self._resources:
            try:
                if hasattr(res, 'engine') and hasattr(res.engine, 'dispose'):
                    res.engine.dispose()
                if hasattr(res, 'db') and hasattr(res.db, '_engine') and hasattr(res.db._engine, 'dispose'):
                    res.db._engine.dispose()
                if hasattr(res, 'dispose') and callable(res.dispose):
                    res.dispose()
                if hasattr(res, 'close') and callable(res.close):
                    res.close()
            except Exception as e:
                logger.debug(f"Resource disposal error: {e}")
        self._resources.clear()

    def __iter__(self):
        return iter((self.db_url, self.is_temp, self.temp_path))


@contextmanager
def get_session_db_context(session_id: Optional[str] = None) -> Generator[SessionDBContext, None, None]:
    """
    Context manager that resolves the database URL for a session.
    If the session has an active uploaded database stored in Redis, extracts it
    to a temporary SQLite file with guaranteed Windows engine disposal and file cleanup.
    Yields a SessionDBContext which also unpacks as (db_url, is_temp, temp_path).
    """
    temp_path = None
    db_url = active_database_path
    ctx = None

    try:
        if session_id:
            active_db_hash = redis_client.get_active_database(session_id)
            if active_db_hash:
                file_data = redis_client.get_uploaded_file(session_id, active_db_hash)
                if file_data:
                    with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
                        f.write(file_data)
                        temp_path = f.name
                    safe_path = temp_path.replace('\\', '/')
                    db_url = f"sqlite:///{safe_path}"

        is_temp = temp_path is not None
        ctx = SessionDBContext(db_url, is_temp, temp_path)
        yield ctx

    finally:
        if ctx:
            ctx.dispose_all()
        gc.collect()
        if temp_path and os.path.exists(temp_path):
            for attempt in range(3):
                try:
                    os.unlink(temp_path)
                    break
                except Exception as e:
                    if attempt == 2:
                        logger.warning(f"Could not delete temp db file {temp_path}: {e}")
                    else:
                        time.sleep(0.05)
                        gc.collect()


def refresh_database_schema(db_url: str, session_id: Optional[str] = None):
    """
    Dynamically re-index schema across SchemaManager, VectorStore, and the 6-Stage CRAG Knowledge Engine.
    Called when a database is uploaded, switched, or reset.
    """
    global schema_manager, vector_store, crag_pipeline, active_database_path
    try:
        sm = SchemaManager(db_url, load_embeddings=False)
        schema_data = sm.get_schema()

        if crag_pipeline is None:
            from app.rag.pipeline import NL2SQLCRAGPipeline
            crag_pipeline = NL2SQLCRAGPipeline(get_embedding_service())

        crag_pipeline.index_schema(schema_data)
        logger.info(f"✅ CRAG Pipeline re-indexed with {len(schema_data.tables)} tables for {db_url}")

        if vector_store is None:
            vector_store = VectorStore(get_embedding_service())

        if session_id:
            try:
                vector_store.clear_session_store(session_id)
            except Exception as e:
                logger.debug(f"clear_session_store error: {e}")
        vector_store.ingest_schema(schema_data)
        logger.info(f"✅ VectorStore re-indexed with {len(schema_data.tables)} tables for {db_url}")

        if session_id is None:
            schema_manager = sm
            active_database_path = db_url

        return schema_data
    except Exception as e:
        logger.error(f"Failed to refresh database schema for {db_url}: {e}")
        return None

