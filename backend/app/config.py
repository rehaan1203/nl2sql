"""Configuration management with Pydantic Settings.
Adopts Friction-standard multi-model AI hierarchy, instant zero-wait startup,
and environment-based configuration.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, field_validator
from typing import List, Optional, Union
from pathlib import Path
import os
import json

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SQLITE_PATH = (BACKEND_DIR / "database" / "nl2sql.db").as_posix()
DEFAULT_UPLOAD_DIR = (BACKEND_DIR / "uploads").as_posix()
DEFAULT_HF_CACHE_DIR = (BACKEND_DIR / "hf_cache").as_posix()
DEFAULT_CHROMA_DIR = (BACKEND_DIR / "chroma_db").as_posix()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "backend/.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="allow",
    )

    # ==========================================
    # Application & Core Server
    # ==========================================
    app_name: str = "NL2SQL Enterprise API"
    app_version: str = "2.0.0"
    debug: bool = False
    log_level: str = "INFO"
    host: str = "0.0.0.0"
    port: int = 8000
    api_prefix: str = "/api/v1"
    # CORS
    cors_origins: Union[List[str], str] = ["http://localhost:3000"]

    @field_validator("cors_origins")
    @classmethod
    def parse_cors_origins(cls, v):
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("[") and v.endswith("]"):
                try:
                    return json.loads(v)
                except Exception:
                    pass
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        return v

    # ==========================================
    # Friction-Style Multi-Model AI Hierarchy
    # ==========================================
    use_ai_service: bool = True

    # Primary: Groq Ultra-Fast Inference (~800 tok/sec, <300ms latency)
    groq_api_key: Optional[str] = None
    groq_model: str = "llama-3.3-70b-versatile"

    # Secondary: Mistral AI (Codestral & SQL Reasoning Specialist)
    mistral_api_key: Optional[str] = None
    mistral_endpoint: str = "https://api.mistral.ai"
    ai_model: str = "mistral-small-latest"
    codestral_model: str = "codestral-latest"

    # Pluggable Fallback: Google Gemini (Large Context)
    google_api_key: Optional[str] = None
    gemini_model: str = "gemini-2.0-flash-exp"

    # AI Service Resilience & Retries
    ai_max_retries: int = 3
    ai_timeout_seconds: int = 30
    ai_backoff_factor: float = 2.0
    max_token_limit: int = 8000

    # Critic Loop Settings
    critic_enabled: bool = True
    critic_max_retries: int = 3
    critic_backoff_factor: float = 2.0

    # ==========================================
    # Instant Zero-Wait Startup & Embedding Strategy
    # ==========================================
    # "deterministic" (0ms boot, 0MB RAM), "cloud_mistral", or "local_hf" (lazy background load)
    rag_embedding_provider: str = "deterministic"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    huggingfacehub_api_token: Optional[str] = None
    hf_cache_dir: str = DEFAULT_HF_CACHE_DIR
    hf_hub_offline: str = "1"
    eager_warmup_in_background: bool = True

    # ==========================================
    # 6-Stage RAG Knowledge Engine Settings
    # ==========================================
    rag_enabled: bool = True
    rag_similarity_threshold: float = 0.55
    rag_top_k: int = 5
    rag_enable_bm25: bool = True
    rag_enable_hyde: bool = True
    rag_enable_graph: bool = True
    rag_enable_crag: bool = True
    rag_enable_compressor: bool = True
    rag_enable_semantic_cache: bool = True
    crag_min_confidence: float = 0.50

    # ==========================================
    # Database & Execution Settings
    # ==========================================
    database_url: str = f"sqlite:///{DEFAULT_SQLITE_PATH}"
    default_database_url: str = f"sqlite:///{DEFAULT_SQLITE_PATH}"
    upload_dir: str = DEFAULT_UPLOAD_DIR
    max_file_size_mb: int = 50
    query_timeout_seconds: int = 10
    sql_execution_timeout: int = 5
    slow_query_threshold: float = 2.0
    max_schema_columns: int = 8
    max_agent_iterations: int = 5

    # Database Connection Pool Configuration
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_recycle: int = 3600
    db_pool_timeout: int = 30

    # ==========================================
    # Redis Cloud Distributed Caching
    # ==========================================
    redis_url: Optional[str] = None
    redis_host: Optional[str] = None
    redis_port: Optional[int] = None
    redis_username: Optional[str] = "default"
    redis_password: Optional[str] = None
    redis_ssl: bool = False
    redis_default_ttl: int = 300
    redis_session_ttl: int = 86400
    redis_file_ttl: int = 86400
    cache_enabled: bool = True
    cache_warmup_enabled: bool = True

    # Natural Language Explanation Configuration
    enable_ai_explanations: bool = True
    explanation_model: str = "mistral-small-latest"
    explanation_temperature: float = 0.3
    explanation_cache_ttl: int = 300


# Singleton settings instance
settings = Settings()
