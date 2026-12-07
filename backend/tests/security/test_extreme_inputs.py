"""Extreme boundary & negative-flow tests for StreamOrchestrator."""
import asyncio
import pytest
from types import SimpleNamespace
from unittest.mock import MagicMock
from app.ai.stream_orchestrator import StreamOrchestrator


@pytest.mark.parametrize("bad_input", [
    "",
    " ",
    "a",
    "?",
    "?????",
    "1234567890",
    "!@#$%^&*()",
    "x " * 600,
    "   \n\t   ",
])
def test_stream_orchestrator_rejects_invalid_inputs_zero_tokens(bad_input):
    async def _run():
        mock_client = MagicMock()
        orchestrator = StreamOrchestrator(crag_pipeline=MagicMock(), genai_client=mock_client)
        events = "".join([e async for e in orchestrator.stream_query(bad_input)])
        assert "invalid_input" in events
        assert '"status": "rejected"' in events
        mock_client.generate.assert_not_called()

    asyncio.run(_run())
