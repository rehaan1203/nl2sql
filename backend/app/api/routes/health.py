"""System health, version, connection pool status, and metrics routing."""
import os
import logging
from fastapi import APIRouter
from fastapi.responses import JSONResponse

import app.api.deps as deps
from app.models.api_models import HealthResponse
from app.config import settings
from app.utils.metrics import metrics
from app.utils.token_tracker import token_tracker

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """Server liveness and dependency status check."""
    db_status = deps.schema_manager is not None
    vs_status = deps.vector_store is not None
    groq_status = bool(settings.groq_api_key)
    mistral_status = bool(settings.mistral_api_key)
    hf_token = settings.huggingfacehub_api_token or os.getenv("HUGGINGFACEHUB_API_TOKEN")
    hf_status = bool(hf_token)
    ai_configured = bool(groq_status or mistral_status or hf_status)

    return HealthResponse(
        status="healthy" if (db_status and vs_status and ai_configured) else "degraded",
        database=db_status,
        vector_store=vs_status,
        ai_configured=ai_configured,
        model=settings.ai_model,
        groq_configured=groq_status,
        huggingface_configured=hf_status,
        version=settings.app_version
    )


@router.get("/version")
async def get_version():
    """Get API version and application info."""
    return {
        "version": settings.app_version,
        "app_name": settings.app_name,
        "primary_model": settings.groq_model,
        "specialist_model": settings.ai_model,
        "embedding_provider": settings.rag_embedding_provider
    }


@router.get("/ready")
async def readiness_check():
    """Readiness probe verifying schema manager, executor, and CRAG pipeline."""
    ready = all([deps.schema_manager is not None, deps.executor is not None, deps.crag_pipeline is not None])
    status_code = 200 if ready else 503
    return JSONResponse(
        status_code=status_code,
        content={
            "ready": ready,
            "schema_manager": deps.schema_manager is not None,
            "executor": deps.executor is not None,
            "crag_pipeline": deps.crag_pipeline is not None,
        },
    )


@router.get("/metrics")
async def get_metrics():
    """Get system, query latency, and token consumption metrics."""
    stats = metrics.get_stats()
    stats["token_usage"] = token_tracker.get_stats()
    return stats


@router.get("/pool/status")
async def get_pool_status():
    """Get connection pool status."""
    try:
        if deps.executor:
            return deps.executor.get_pool_status()
        return {"status": "pool_not_available"}
    except Exception as e:
        return {"error": str(e)}
