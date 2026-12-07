"""AI client failover & prompt truncation extreme tests."""
from types import SimpleNamespace
from unittest.mock import MagicMock
from app.ai.client import GenAIClient


def test_genai_client_failover_groq_to_mistral():
    client = GenAIClient()
    mock_groq = MagicMock()
    mock_groq.chat.completions.create.side_effect = RuntimeError("429 rate limit")
    mock_mistral = MagicMock()
    mock_mistral.chat.complete.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="SELECT COUNT(*) FROM orders"))],
        usage=SimpleNamespace(prompt_tokens=60, completion_tokens=12),
    )
    client._groq_client = mock_groq
    client._mistral_client = mock_mistral

    out = client.generate("Count orders", operation="sql_generation")
    assert "SELECT COUNT(*) FROM orders" in out
    mock_mistral.chat.complete.assert_called_once()


def test_genai_client_truncates_oversized_prompt():
    client = GenAIClient()
    mock_groq = MagicMock()
    mock_groq.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="SELECT 1"))],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
    )
    client._groq_client = mock_groq

    huge_prompt = "A" * 100000
    client.generate(huge_prompt, operation="sql_generation")
    sent_messages = mock_groq.chat.completions.create.call_args.kwargs["messages"]
    assert len(sent_messages[-1]["content"]) < 100000
