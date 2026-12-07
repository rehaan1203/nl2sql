"""Route aggregator package for NL2SQL API.
Mounts all modular sub-routers under both legacy /api and versioned /api/v1 prefixes.
"""
from fastapi import APIRouter
from app.api.routes import query, streaming, schema, database, history, suggestions, health, cache

api_router = APIRouter()

# Mount all domain routers
api_router.include_router(query.router)
api_router.include_router(streaming.router)
api_router.include_router(schema.router)
api_router.include_router(database.router)
api_router.include_router(history.router)
api_router.include_router(suggestions.router)
api_router.include_router(health.router)
api_router.include_router(cache.router)

__all__ = [
    "api_router",
    "query",
    "streaming",
    "schema",
    "database",
    "history",
    "suggestions",
    "health"
]
