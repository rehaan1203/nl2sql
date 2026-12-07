"""Cache inspection and management routes."""
import logging
from fastapi import APIRouter

import app.api.deps as deps

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Cache"])


@router.get("/cache/stats")
async def get_cache_stats():
    """Return Semantic Vector Cache and Redis cache statistics."""
    semantic_stats = {}
    if deps.crag_pipeline and hasattr(deps.crag_pipeline, "semantic_cache"):
        semantic_stats = dict(deps.crag_pipeline.semantic_cache.stats)
        semantic_stats["entries"] = len(deps.crag_pipeline.semantic_cache._cache)

    return {
        "semantic_cache": semantic_stats,
        "redis_connected": deps.redis_client.is_connected() if deps.redis_client else False,
    }


@router.post("/cache/clear")
async def clear_caches():
    """Clear both Semantic Vector Cache and Redis query cache."""
    if deps.crag_pipeline and hasattr(deps.crag_pipeline, "semantic_cache"):
        deps.crag_pipeline.semantic_cache.clear()
    if deps.redis_client:
        deps.redis_client.invalidate_all_cache()

    return {"success": True, "message": "All caches cleared"}
