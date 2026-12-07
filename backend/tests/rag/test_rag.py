"""Hermetic Unit & Integration Tests for Phase 3: 6-Stage NL2SQL CRAG Knowledge Engine."""
import sys
import os
import pytest
from typing import List, Dict

# Ensure backend root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.rag.models import (
    SchemaChunk,
    ChunkType,
    CRAGGradeStatus,
    JoinPath
)
from app.rag.hyde_expander import HySEExpander
from app.rag.bm25_scorer import BM25Index
from app.rag.hybrid_retriever import HybridSchemaRetriever
from app.rag.graph_store import SchemaGraphStore
from app.rag.compressor import ContextualCompressor
from app.rag.crag_evaluator import CRAGEvaluator
from app.rag.semantic_cache import SemanticVectorCache
from app.rag.pipeline import NL2SQLCRAGPipeline
from app.rag.embedding_service import EmbeddingService
from app.models.api_models import SchemaResponse, TableSchema, ColumnSchema


@pytest.fixture
def sample_schema_chunks() -> List[SchemaChunk]:
    """Sample schema chunks for testing hybrid retrieval."""
    return [
        SchemaChunk(
            id="table:users",
            table_name="users",
            chunk_type=ChunkType.TABLE,
            content="Table users containing customer profiles, user_id, email, tier, state, and created_at."
        ),
        SchemaChunk(
            id="col:users.user_id",
            table_name="users",
            column_name="user_id",
            chunk_type=ChunkType.COLUMN,
            content="Column users.user_id type INTEGER primary key.",
            is_primary_key=True
        ),
        SchemaChunk(
            id="col:users.tier",
            table_name="users",
            column_name="tier",
            chunk_type=ChunkType.COLUMN,
            content="Column users.tier type VARCHAR vip status.",
            sample_values=["VIP", "STANDARD", "TRIAL"]
        ),
        SchemaChunk(
            id="table:orders",
            table_name="orders",
            chunk_type=ChunkType.TABLE,
            content="Table orders containing purchase transactions, order_id, user_id, amount, status, and created_at."
        ),
        SchemaChunk(
            id="col:orders.amount",
            table_name="orders",
            column_name="amount",
            chunk_type=ChunkType.COLUMN,
            content="Column orders.amount type DECIMAL monetary revenue total spend.",
            data_type="DECIMAL"
        ),
        SchemaChunk(
            id="table:products",
            table_name="products",
            chunk_type=ChunkType.TABLE,
            content="Table products containing catalog items, product_id, title, price, category."
        ),
        SchemaChunk(
            id="table:order_items",
            table_name="order_items",
            chunk_type=ChunkType.TABLE,
            content="Junction table order_items linking orders and products via order_id and product_id."
        )
    ]


@pytest.fixture
def mock_schema_response() -> SchemaResponse:
    """Mock SchemaResponse matching an e-commerce database."""
    return SchemaResponse(
        tables=[
            TableSchema(
                name="users",
                columns=[
                    ColumnSchema(name="id", type="INTEGER", nullable=False, primary_key=True),
                    ColumnSchema(name="name", type="TEXT", nullable=False, primary_key=False),
                    ColumnSchema(name="email", type="TEXT", nullable=False, primary_key=False),
                    ColumnSchema(name="tier", type="TEXT", nullable=True, primary_key=False),
                ],
                row_count=100,
                sample_data=[{"id": 1, "name": "Alice", "email": "alice@example.com", "tier": "VIP"}]
            ),
            TableSchema(
                name="orders",
                columns=[
                    ColumnSchema(name="id", type="INTEGER", nullable=False, primary_key=True),
                    ColumnSchema(name="user_id", type="INTEGER", nullable=False, primary_key=False, foreign_key="users.id"),
                    ColumnSchema(name="amount", type="REAL", nullable=False, primary_key=False),
                    ColumnSchema(name="status", type="TEXT", nullable=False, primary_key=False),
                ],
                row_count=500,
                sample_data=[{"id": 101, "user_id": 1, "amount": 250.0, "status": "completed"}]
            ),
            TableSchema(
                name="order_items",
                columns=[
                    ColumnSchema(name="id", type="INTEGER", nullable=False, primary_key=True),
                    ColumnSchema(name="order_id", type="INTEGER", nullable=False, primary_key=False, foreign_key="orders.id"),
                    ColumnSchema(name="product_id", type="INTEGER", nullable=False, primary_key=False, foreign_key="products.id"),
                    ColumnSchema(name="quantity", type="INTEGER", nullable=False, primary_key=False),
                ],
                row_count=1200,
                sample_data=[{"id": 1, "order_id": 101, "product_id": 5, "quantity": 2}]
            ),
            TableSchema(
                name="products",
                columns=[
                    ColumnSchema(name="id", type="INTEGER", nullable=False, primary_key=True),
                    ColumnSchema(name="name", type="TEXT", nullable=False, primary_key=False),
                    ColumnSchema(name="price", type="REAL", nullable=False, primary_key=False),
                ],
                row_count=50,
                sample_data=[{"id": 5, "name": "Laptop", "price": 1200.0}]
            ),
        ],
        total_tables=4,
        relationships={
            "orders": ["users"],
            "order_items": ["orders", "products"]
        }
    )


class TestPhase3CRAGKnowledgeEngine:
    """Test suite covering all 6 stages of the CRAG Knowledge Engine."""

    # -------------------------------------------------------------
    # Stage 1: HySE Query Expansion Tests
    # -------------------------------------------------------------
    def test_hyse_query_expansion(self):
        expander = HySEExpander()
        query = "How much revenue did VIP customers spend last month?"
        expanded = expander.expand_query(query)

        # Assert synonym expansion preserves original query and appends technical terms
        assert "revenue" in expanded
        assert "amount" in expanded or "total" in expanded
        assert "users" in expanded or "customer_id" in expanded

        # Test hypothetical SQL generation
        sql_skel = expander.generate_hypothetical_sql("What is the total revenue for orders?", ["orders", "users"])
        assert "SELECT SUM" in sql_skel or "SELECT" in sql_skel
        assert "orders" in sql_skel

    # -------------------------------------------------------------
    # Stage 2: BM25 Lexical Scorer Tests
    # -------------------------------------------------------------
    def test_bm25_exact_matching(self, sample_schema_chunks):
        bm25 = BM25Index()
        bm25.index_chunks(sample_schema_chunks)

        # Search for exact column identifier
        results = bm25.search("user_id", top_k=3)
        assert len(results) > 0
        top_chunk, score = results[0]
        assert "users" in top_chunk.table_name
        assert score > 0.0

        # Search for domain synonym
        revenue_results = bm25.search("revenue", top_k=3)
        assert len(revenue_results) > 0
        top_chunk, _ = revenue_results[0]
        assert top_chunk.table_name == "orders" or "amount" in top_chunk.content

    # -------------------------------------------------------------
    # Stage 2: Hybrid Schema Retriever (BM25 + Dense RRF) Tests
    # -------------------------------------------------------------
    def test_rrf_hybrid_retrieval(self, sample_schema_chunks):
        embedding_svc = EmbeddingService(dimension=384, provider="deterministic")
        retriever = HybridSchemaRetriever(embedding_service=embedding_svc, rrf_k=60)
        retriever.index_chunks(sample_schema_chunks)

        results = retriever.retrieve("customers who bought products", top_k=4)
        assert len(results) == 4
        assert results[0].modality == "hybrid_rrf"
        assert results[0].rank == 1

        # Check that relevant chunks are retrieved
        retrieved_ids = [r.chunk.id for r in results]
        assert any("users" in cid for cid in retrieved_ids)
        assert any("products" in cid or "orders" in cid for cid in retrieved_ids)

    # -------------------------------------------------------------
    # Stage 3: SchemaGraph DAG Join Path Discovery Tests
    # -------------------------------------------------------------
    def test_schema_graph_direct_and_multihop_joins(self):
        graph = SchemaGraphStore()
        # Add tables: users -> orders -> order_items -> products
        graph.add_relationship("orders", "user_id", "users", "id")
        graph.add_relationship("order_items", "order_id", "orders", "id")
        graph.add_relationship("order_items", "product_id", "products", "id")

        # 1. Direct 1-hop join: users <-> orders
        path1 = graph.find_shortest_join_path("users", "orders")
        assert path1 is not None
        assert path1.hop_count == 1
        assert "FROM users INNER JOIN orders ON" in path1.sql_join_clause

        # 2. Multi-hop 3-hop junction join: users <-> products
        path2 = graph.find_shortest_join_path("users", "products")
        assert path2 is not None
        assert path2.hop_count == 3
        assert path2.tables == ["users", "orders", "order_items", "products"]
        assert "users.id = orders.user_id" in path2.sql_join_clause or "orders.user_id = users.id" in path2.sql_join_clause
        assert "order_items" in path2.sql_join_clause

        # 3. Multi-table spanning resolution: ['users', 'products']
        multi_path = graph.resolve_multi_table_joins(["users", "products"])
        assert multi_path is not None
        assert "users" in multi_path.tables
        assert "products" in multi_path.tables
        assert "order_items" in multi_path.tables  # Junction table discovered automatically!

    # -------------------------------------------------------------
    # Stage 4: Contextual Schema Compressor Tests
    # -------------------------------------------------------------
    def test_contextual_compressor(self):
        compressor = ContextualCompressor(max_columns_per_table=4)
        tables_data = {
            "users": {
                "columns": ["id", "email", "name", "password_hash", "token", "phone", "tier", "created_at"],
                "pks": ["id"],
                "fks": [],
                "samples": {"tier": ["VIP", "STANDARD"]}
            }
        }

        ctx = compressor.compress(query="Find VIP users", tables_data=tables_data)
        assert "users" in ctx.tables
        cols = ctx.columns_by_table["users"]

        # Ensure PK is preserved
        assert "id" in cols
        # Ensure query matching column 'tier' is preserved
        assert "tier" in cols
        # Ensure total columns did not exceed max budget
        assert len(cols) <= 4
        # Ensure sample values are injected
        assert "users.tier" in ctx.sample_values_context
        assert "VIP" in ctx.sample_values_context["users.tier"]

    # -------------------------------------------------------------
    # Stage 5: CRAG Evaluator Confidence Grading Tests
    # -------------------------------------------------------------
    def test_crag_evaluator_grading(self):
        evaluator = CRAGEvaluator(min_confident_score=0.70, min_ambiguous_score=0.40)
        graph = SchemaGraphStore()
        graph.add_relationship("orders", "user_id", "users", "id")

        # 1. High confidence (matching table & columns & valid join)
        grade_good = evaluator.evaluate(
            query="Show user orders with total amount",
            retrieved_tables=["users", "orders"],
            retrieved_columns={"users": ["id", "name"], "orders": ["id", "amount", "user_id"]},
            graph_store=graph
        )
        assert grade_good.status == CRAGGradeStatus.CORRECT
        assert grade_good.confidence_score >= 0.70

        # 2. Ambiguous / Disconnected tables
        disconnected_graph = SchemaGraphStore()
        disconnected_graph.add_table("users")
        disconnected_graph.add_table("logs")

        grade_ambiguous = evaluator.evaluate(
            query="Show users and logs",
            retrieved_tables=["users", "logs"],
            retrieved_columns={"users": ["id"], "logs": ["id"]},
            graph_store=disconnected_graph
        )
        assert grade_ambiguous.status in (CRAGGradeStatus.AMBIGUOUS, CRAGGradeStatus.INCORRECT)
        assert grade_ambiguous.confidence_score < 0.70

    # -------------------------------------------------------------
    # Stage 6: Semantic Vector Cache Tests
    # -------------------------------------------------------------
    def test_semantic_cache_hit_and_miss(self):
        cache = SemanticVectorCache(similarity_threshold=0.92)

        query = "Show all active users in California"
        sql = "SELECT * FROM users WHERE status = 'active' AND state = 'CA';"
        cache.put(query, sql, tables_used=["users"])

        # 1. Exact or near-identical query -> Cache HIT in < 5ms
        hit_entry = cache.get("Show all active users in California")
        assert hit_entry is not None
        assert hit_entry.sql == sql
        assert hit_entry.hit_count == 1

        # 2. Semantic query variant with punctuation/case -> Cache HIT (sim > 0.95)
        sem_hit = cache.get("show all active users in california!")
        assert sem_hit is not None
        assert sem_hit.sql == sql

        # 3. Completely unrelated query -> Cache MISS
        miss_entry = cache.get("Calculate monthly revenue per product category")
        assert miss_entry is None

        # 4. Table invalidation
        cache.invalidate_tables(["users"])
        invalidated = cache.get("Show all active users in California")
        assert invalidated is None

    # -------------------------------------------------------------
    # Full End-to-End Pipeline Integration Test
    # -------------------------------------------------------------
    def test_e2e_crag_pipeline(self, mock_schema_response):
        pipeline = NL2SQLCRAGPipeline()
        pipeline.index_schema(mock_schema_response)

        # Execute full 6-stage flow for a multi-table query
        compressed_ctx, cached = pipeline.resolve_context(
            natural_language="Find total revenue by product for VIP users"
        )

        assert cached is None  # Initial cache miss
        assert compressed_ctx is not None
        assert len(compressed_ctx.tables) >= 2
        assert "users" in compressed_ctx.tables
        assert compressed_ctx.crag_grade is not None
        assert compressed_ctx.crag_grade.status in (CRAGGradeStatus.CORRECT, CRAGGradeStatus.AMBIGUOUS)
        assert len(compressed_ctx.schema_prompt_text) > 0

        # Now put in semantic cache and verify instant hit
        pipeline.semantic_cache.put(
            "Find total revenue by product for VIP users",
            "SELECT p.name, SUM(o.amount) FROM users u JOIN orders o ON u.id = o.user_id JOIN order_items oi ON o.id = oi.order_id JOIN products p ON oi.product_id = p.id WHERE u.tier = 'VIP' GROUP BY p.name;",
            tables_used=["users", "orders", "order_items", "products"]
        )

        second_ctx, second_cached = pipeline.resolve_context(
            natural_language="Find total revenue by product for VIP users"
        )
        assert second_cached is not None
        assert "SELECT p.name" in second_cached.sql
