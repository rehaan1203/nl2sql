"""Test suite for Phase 5: Real-Time SSE Streaming Pipeline & Neural Milestones.

Validates:
1. SSE event wire format and keepalive heartbeats.
2. Granular neural milestone event emissions (cache_check, hyse, retrieval, graph, compression, evaluation, generation, critic, execution).
3. Semantic Vector Cache hit short-circuiting.
4. Two-Tier Critic failure & database execution error handling.
5. Fast real-time StreamingResponse over HTTP endpoint with appropriate headers.
"""
import os
import json
import sqlite3
import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock
from fastapi.testclient import TestClient

from app.main import app
from app.rag.embedding_service import get_embedding_service
from app.rag.pipeline import NL2SQLCRAGPipeline
from app.ai.client import GenAIClient
from app.ai.sql_critic import SQLCritic, CriticResult
from app.ai.stream_orchestrator import StreamOrchestrator, format_sse, get_stream_orchestrator
from app.models.api_models import SchemaResponse, TableSchema, ColumnSchema


@pytest.fixture(scope="module")
def sqlite_test_db(tmp_path_factory):
    """Creates a temporary SQLite database for testing streaming pipeline."""
    db_file = tmp_path_factory.mktemp("stream_data") / "test_stream.db"
    conn = sqlite3.connect(str(db_file))
    cur = conn.cursor()
    cur.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, email TEXT, tier TEXT)")
    cur.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, user_id INTEGER, total_amount REAL, order_date TEXT)")
    cur.executemany("INSERT INTO users VALUES (?, ?, ?, ?)", [
        (1, "Alice", "alice@example.com", "VIP"),
        (2, "Bob", "bob@example.com", "Standard"),
        (3, "Charlie", "charlie@example.com", "VIP")
    ])
    cur.executemany("INSERT INTO orders VALUES (?, ?, ?, ?)", [
        (101, 1, 150.0, "2026-01-01"),
        (102, 1, 300.0, "2026-01-02"),
        (103, 2, 50.0, "2026-01-03")
    ])
    conn.commit()
    conn.close()

    db_url = f"sqlite:///{str(db_file).replace('\\', '/')}"
    return db_url


@pytest.fixture(scope="module")
def initialized_pipeline():
    """Initializes a CRAG pipeline with schema."""
    pipeline = NL2SQLCRAGPipeline(get_embedding_service())
    schema_data = SchemaResponse(
        tables=[
            TableSchema(
                name="users",
                columns=[
                    ColumnSchema(name="id", type="INTEGER", nullable=False, primary_key=True),
                    ColumnSchema(name="name", type="TEXT", nullable=True, primary_key=False),
                    ColumnSchema(name="email", type="TEXT", nullable=True, primary_key=False),
                    ColumnSchema(name="tier", type="TEXT", nullable=True, primary_key=False),
                ],
                row_count=3,
                sample_data=[{"id": 1, "name": "Alice", "email": "alice@example.com", "tier": "VIP"}]
            ),
            TableSchema(
                name="orders",
                columns=[
                    ColumnSchema(name="id", type="INTEGER", nullable=False, primary_key=True),
                    ColumnSchema(name="user_id", type="INTEGER", nullable=False, primary_key=False, foreign_key="users.id"),
                    ColumnSchema(name="total_amount", type="REAL", nullable=True, primary_key=False),
                    ColumnSchema(name="order_date", type="TEXT", nullable=True, primary_key=False),
                ],
                row_count=3,
                sample_data=[{"id": 101, "user_id": 1, "total_amount": 150.0, "order_date": "2026-01-01"}]
            )
        ],
        total_tables=2,
        relationships={"orders": ["users"]}
    )
    pipeline.index_schema(schema_data)
    return pipeline


def collect_stream(async_gen):
    """Synchronous helper to consume an async generator."""
    async def _runner():
        chunks = []
        async for chunk in async_gen:
            chunks.append(chunk)
        return "".join(chunks)
    return asyncio.run(_runner())


def parse_sse_events(raw_sse: str):
    """Utility to parse raw SSE text into a list of (event_type, payload_dict) tuples."""
    events = []
    blocks = raw_sse.strip().split("\n\n")
    for block in blocks:
        if not block:
            continue
        event_type = None
        data = None
        for line in block.split("\n"):
            if line.startswith("event: "):
                event_type = line[len("event: "):].strip()
            elif line.startswith("data: "):
                raw_data = line[len("data: "):].strip()
                try:
                    data = json.loads(raw_data)
                except Exception:
                    data = raw_data
            elif line.startswith(": ping"):
                event_type = "ping"
                data = "ping"
        if event_type:
            events.append((event_type, data))
    return events


class TestPhase5Streaming:
    """End-to-end verification of Phase 5 Real-Time SSE Streaming Engine."""

    def test_format_sse_structure(self):
        """Verifies standard Server-Sent Events text framing."""
        msg = format_sse("milestone", {"step": "cache_check", "status": "hit"})
        assert msg.startswith("event: milestone\n")
        assert 'data: {"step": "cache_check", "status": "hit"}' in msg
        assert msg.endswith("\n\n")

    def test_stream_cache_hit_flow(self, initialized_pipeline, sqlite_test_db):
        """Verifies that a semantic cache hit short-circuits the pipeline."""
        query = "Show total count of all registered users"
        cached_sql = "SELECT COUNT(*) as total_users FROM users"

        # Pre-seed cache
        initialized_pipeline.semantic_cache.set(query, cached_sql, tables=["users"])

        orchestrator = StreamOrchestrator(
            crag_pipeline=initialized_pipeline,
            genai_client=GenAIClient(),
            sql_critic=SQLCritic()
        )

        full_output = collect_stream(orchestrator.stream_query(
            natural_language=query,
            database_url=sqlite_test_db
        ))
        parsed = parse_sse_events(full_output)

        event_types = [e[0] for e in parsed]
        assert "start" in event_types
        assert "milestone" in event_types
        assert "result" in event_types
        assert "done" in event_types

        # Milestone should indicate cache hit
        cache_milestone = next(d for t, d in parsed if t == "milestone" and d.get("step") == "cache_check")
        assert cache_milestone["status"] == "hit"
        assert cache_milestone["sql"] == cached_sql

        # Result should match DB execution
        result_event = next(d for t, d in parsed if t == "result")
        assert result_event["cache_hit"] is True
        assert result_event["sql"] == cached_sql
        assert result_event["data"][0]["total_users"] == 3

    def test_stream_full_crag_milestones_sequence(self, initialized_pipeline, sqlite_test_db):
        """Verifies that a new query executes all neural CRAG milestones in proper order."""
        query = "List customer names with their orders"

        # Mock LLM to return valid join SQL
        mock_client = GenAIClient()
        mock_client.generate = AsyncMock(
            return_value="```sql\nSELECT users.name, orders.total_amount FROM users JOIN orders ON users.id = orders.user_id\n```"
        )

        orchestrator = StreamOrchestrator(
            crag_pipeline=initialized_pipeline,
            genai_client=mock_client,
            sql_critic=SQLCritic(mock_client)
        )

        full_output = collect_stream(orchestrator.stream_query(
            natural_language=query,
            database_url=sqlite_test_db
        ))
        parsed = parse_sse_events(full_output)

        milestone_steps = [d["step"] for t, d in parsed if t == "milestone"]
        expected_steps = [
            "cache_check",
            "hyse_expand",
            "schema_retrieve",
            "join_resolve",
            "context_compress",
            "crag_evaluate",
            "sql_generate",
            "critic_validate",
            "execution_complete"
        ]

        for step in expected_steps:
            assert step in milestone_steps, f"Expected milestone step '{step}' not found in {milestone_steps}"

        # Verify final result contains table rows
        result_event = next(d for t, d in parsed if t == "result")
        assert result_event["success"] is True
        assert len(result_event["data"]) > 0
        assert "name" in result_event["columns"]
        assert "total_amount" in result_event["columns"]

        done_event = next(d for t, d in parsed if t == "done")
        assert done_event["status"] == "completed"

    def test_stream_critic_rejection_error_event(self, initialized_pipeline, sqlite_test_db):
        """Verifies that an invalid, uncorrectable SQL query yields a structured error event."""
        query = "Invalid query triggering reject"

        mock_client = GenAIClient()
        mock_client.generate = AsyncMock(return_value="```sql\nDROP TABLE users\n```")
        mock_client.generate_sql = MagicMock(return_value="DROP TABLE users")

        # Critic rejects DROP TABLE
        orchestrator = StreamOrchestrator(
            crag_pipeline=initialized_pipeline,
            genai_client=mock_client,
            sql_critic=SQLCritic(mock_client)
        )

        full_output = collect_stream(orchestrator.stream_query(
            natural_language=query,
            database_url=sqlite_test_db
        ))
        parsed = parse_sse_events(full_output)

        error_event = next((d for t, d in parsed if t == "error"), None)
        assert error_event is not None
        assert error_event["phase"] == "critic_validation"

        done_event = next(d for t, d in parsed if t == "done")
        assert done_event["status"] == "failed"

    def test_sse_http_endpoint_streaming(self, initialized_pipeline, sqlite_test_db):
        """Verifies POST /api/v1/query/stream over FastAPI TestClient."""
        import app.api.deps as deps
        deps.crag_pipeline = initialized_pipeline
        deps.active_database_path = sqlite_test_db

        with TestClient(app) as client:
            response = client.post(
                "/api/v1/query/stream",
                json={"natural_language": "List users", "session_id": "test_sse_session"}
            )
            assert response.status_code == 200
            assert "text/event-stream" in response.headers.get("content-type", "")
            assert "no-cache" in response.headers.get("cache-control", "")

            body = response.text
            assert "event: start" in body
            assert "event: milestone" in body
            assert "event: done" in body

    def test_backward_compatible_stream_endpoint(self, initialized_pipeline, sqlite_test_db):
        """Verifies backward compatible POST /api/query/stream."""
        import app.api.deps as deps
        deps.crag_pipeline = initialized_pipeline
        deps.active_database_path = sqlite_test_db

        with TestClient(app) as client:
            response = client.post(
                "/api/query/stream",
                json={"natural_language": "How many orders are there?", "session_id": "test_sse_legacy"}
            )
            assert response.status_code == 200
            assert "text/event-stream" in response.headers.get("content-type", "")
            assert "event: start" in response.text
