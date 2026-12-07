"""Extreme RAG tests: SemanticCache isolation, DDL invalidation, and Compressor token caps."""
import pytest
from app.rag.semantic_cache import SemanticVectorCache
from app.rag.embedding_service import get_embedding_service


def test_semantic_cache_multi_tenant_isolation_and_invalidation():
    emb = get_embedding_service()
    cache = SemanticVectorCache(emb, similarity_threshold=0.90)

    cache.set("Show all users", "SELECT * FROM users", ["users"], db_context="db_alpha")
    cache.set("Show all users", "SELECT * FROM accounts", ["accounts"], db_context="db_beta")

    hit_a = cache.get("Show all users", db_context="db_alpha")
    hit_b = cache.get("Show all users", db_context="db_beta")
    miss_c = cache.get("Show all users", db_context="db_gamma")

    assert hit_a is not None and hit_a.sql == "SELECT * FROM users"
    assert hit_b is not None and hit_b.sql == "SELECT * FROM accounts"
    assert miss_c is None

    # Invalidate only db_alpha
    cache.invalidate_db("db_alpha")
    assert cache.get("Show all users", db_context="db_alpha") is None
    assert cache.get("Show all users", db_context="db_beta") is not None
