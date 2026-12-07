"""Unit tests for SemanticVectorCache."""
from app.rag.semantic_cache import SemanticVectorCache
from app.rag.embedding_service import get_embedding_service


def test_semantic_cache_hit_miss_and_clear():
    cache = SemanticVectorCache(get_embedding_service(), similarity_threshold=0.92)
    cache.set("Count users", "SELECT COUNT(*) FROM users", ["users"], db_context="default")
    assert cache.get("Count users", db_context="default") is not None
    cache.clear()
    assert cache.get("Count users", db_context="default") is None
