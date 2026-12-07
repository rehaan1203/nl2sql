"""Unit tests for HybridSchemaRetriever."""
from app.rag.hybrid_retriever import HybridSchemaRetriever
from app.rag.embedding_service import get_embedding_service
from app.rag.models import SchemaChunk


def test_hybrid_retriever_rrf_returns_bounded_results():
    emb = get_embedding_service()
    retriever = HybridSchemaRetriever(emb)
    retriever.index_chunks([
        SchemaChunk(id="users", table_name="users", content="users id name email"),
        SchemaChunk(id="orders", table_name="orders", content="orders id user_id total"),
    ])
    hits = retriever.retrieve("users email", top_k=1)
    assert len(hits) <= 1
