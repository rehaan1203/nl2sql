"""Unit tests for BM25Index."""
from app.rag.bm25_scorer import BM25Index
from app.rag.models import SchemaChunk


def test_bm25_scorer_ranks_exact_matches_higher():
    index = BM25Index()
    index.index_chunks([
        SchemaChunk(id="users", table_name="users", content="users id name email created_at"),
        SchemaChunk(id="orders", table_name="orders", content="orders id user_id total amount"),
    ])
    results = index.search("users email", top_k=2)
    assert len(results) >= 1
    assert results[0][0].table_name == "users"
