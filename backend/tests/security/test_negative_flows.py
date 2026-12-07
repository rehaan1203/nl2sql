"""Dedicated negative-flow tests for StreamOrchestrator, API error handling, and database routes."""
import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.ai.stream_orchestrator import StreamOrchestrator


def test_stream_orchestrator_negative_flows_zero_tokens():
    async def _run():
        mock_pipeline = MagicMock()
        mock_client = MagicMock()
        orchestrator = StreamOrchestrator(
            crag_pipeline=mock_pipeline,
            genai_client=mock_client,
        )

        # 1. Empty / short input
        events_short = [e async for e in orchestrator.stream_query("a")]
        joined_short = "".join(events_short)
        assert "invalid_input" in joined_short
        assert '"status": "rejected"' in joined_short
        mock_client.generate.assert_not_called()

        # 2. Gibberish / punctuation-only input
        events_gib = [e async for e in orchestrator.stream_query("????? 12345")]
        joined_gib = "".join(events_gib)
        assert "invalid_input" in joined_gib
        mock_client.generate.assert_not_called()

        # 3. Oversized input (> 1000 chars)
        events_long = [e async for e in orchestrator.stream_query("x " * 600)]
        joined_long = "".join(events_long)
        assert "invalid_input" in joined_long
        mock_client.generate.assert_not_called()

        # 4. Empty database (0 tables)
        mock_pipeline.schema_data = SimpleNamespace(tables=[])
        events_empty_db = [e async for e in orchestrator.stream_query("Show all users")]
        joined_empty_db = "".join(events_empty_db)
        assert "empty_database" in joined_empty_db
        mock_client.generate.assert_not_called()

    asyncio.run(_run())


def test_upload_invalid_extension_rejected(test_client):
    """Uploading a non-SQLite file extension must be rejected with 400."""
    res = test_client.post(
        "/api/database/upload",
        files={"file": ("not_a_db.txt", b"hello world", "text/plain")},
        headers={"X-Session-ID": "neg_test_session"},
    )
    assert res.status_code == 400


def test_delete_nonexistent_database_returns_404(test_client):
    """Deleting a non-existent database hash must return 404."""
    res = test_client.delete(
        "/api/database/nonexistent_hash_999",
        headers={"X-Session-ID": "neg_test_session"},
    )
    assert res.status_code == 404
