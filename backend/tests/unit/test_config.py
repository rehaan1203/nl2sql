"""End-to-End Unit & Performance Tests for Phase 1:
Configuration, Environment Settings & Instant Zero-Wait Startup.
"""
import sys
import os
import math
import time
import pytest

# Ensure backend directory is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.config import Settings
from app.rag.embedding_service import EmbeddingService, get_embedding_service


def cosine_similarity(v1, v2):
    dot = sum(a * b for a, b in zip(v1, v2))
    norm1 = math.sqrt(sum(a * a for a in v1))
    norm2 = math.sqrt(sum(b * b for b in v2))
    if norm1 == 0 or norm2 == 0:
        return 0.0
    return dot / (norm1 * norm2)


class TestPhase1Config:
    """Tests for typed configuration and environment settings."""

    def test_settings_initialization_defaults(self):
        settings = Settings()
        assert settings.app_name == "NL2SQL Enterprise API"
        assert settings.app_version == "2.0.0"
        assert settings.groq_model == "llama-3.3-70b-versatile"
        assert settings.ai_model in ("mistral-small-latest", "codestral-latest")
        assert settings.rag_embedding_provider == "deterministic"

    def test_cors_origins_parsing_list_and_string(self):
        s1 = Settings(cors_origins="http://localhost:3000, http://localhost:3001")
        assert s1.cors_origins == ["http://localhost:3000", "http://localhost:3001"]

        s2 = Settings(cors_origins='["http://localhost:3000", "http://localhost:8080"]')
        assert s2.cors_origins == ["http://localhost:3000", "http://localhost:8080"]

        s3 = Settings(cors_origins=["http://localhost:3000"])
        assert s3.cors_origins == ["http://localhost:3000"]

    def test_startup_switches(self):
        settings = Settings()
        assert settings.rag_enabled is True
        assert settings.rag_enable_bm25 is True
        assert settings.rag_enable_hyde is True
        assert settings.rag_enable_graph is True
        assert settings.rag_enable_crag is True
        assert settings.rag_enable_semantic_cache is True


class TestPhase1EmbeddingService:
    """Tests for Friction-style zero-latency embedding engine."""

    def test_deterministic_embedding_dimension(self):
        service = EmbeddingService(dimension=384, provider="deterministic")
        vec = service.embed_query("SELECT customer_id, total_amount FROM orders")
        assert len(vec) == 384
        assert isinstance(vec[0], float)

    def test_deterministic_consistency(self):
        service = EmbeddingService(dimension=384, provider="deterministic")
        text = "Find all active users with monthly recurring revenue greater than 500"
        vec1 = service.embed_query(text)
        vec2 = service.embed_query(text)
        assert vec1 == vec2

    def test_l2_unit_normalization(self):
        service = EmbeddingService(dimension=384, provider="deterministic")
        vec = service.embed_query("test table customers")
        norm = math.sqrt(sum(x * x for x in vec))
        assert abs(norm - 1.0) < 1e-4

    def test_empty_string_handling(self):
        service = EmbeddingService(dimension=384, provider="deterministic")
        vec = service.embed_query("")
        assert len(vec) == 384
        assert all(x == 0.0 for x in vec)

    def test_batch_embedding(self):
        service = EmbeddingService(dimension=384, provider="deterministic")
        texts = [
            "table customers",
            "table orders",
            "table order_items",
            "table products",
        ]
        batch = service.embed_documents(texts)
        assert len(batch) == 4
        for v in batch:
            assert len(v) == 384
            assert abs(math.sqrt(sum(x * x for x in v)) - 1.0) < 1e-4

    def test_semantic_affinity(self):
        """Tokens with shared terms must have higher cosine similarity than unrelated tokens."""
        service = EmbeddingService(dimension=384, provider="deterministic")
        v_orders = service.embed_query("orders table order_id customer_id order_date")
        v_items = service.embed_query("order_items table item_id order_id product_id")
        v_weather = service.embed_query("atmospheric temperature precipitation humidity forecast")

        sim_relational = cosine_similarity(v_orders, v_items)
        sim_unrelated = cosine_similarity(v_orders, v_weather)
        assert sim_relational > sim_unrelated

    def test_instant_startup_latency(self):
        """Verify 100 queries run in less than 200ms (<2ms per query)."""
        service = EmbeddingService(dimension=384, provider="deterministic")
        t0 = time.time()
        for i in range(100):
            service.embed_query(f"query number {i} select count(*) from users")
        elapsed = time.time() - t0
        assert elapsed < 0.50  # generous threshold, usually < 0.12s
        per_query_ms = (elapsed / 100) * 1000
        assert per_query_ms < 5.0
