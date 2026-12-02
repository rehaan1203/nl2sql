"""NL2SQL Multi-Model AI Engine Package.

Provides:
- GenAIClient: Multiplexer routing between Groq (primary), Mistral (specialist), and Gemini (fallback).
- SQLCritic: Two-tier validator with EXPLAIN QUERY PLAN and self-healing loop.
"""
from app.ai.client import GenAIClient, get_genai_client, extract_sql_code
from app.ai.sql_critic import SQLCritic, CriticResult
from app.ai.stream_orchestrator import StreamOrchestrator, get_stream_orchestrator, format_sse

__all__ = [
    "GenAIClient",
    "get_genai_client",
    "extract_sql_code",
    "SQLCritic",
    "CriticResult",
    "StreamOrchestrator",
    "get_stream_orchestrator",
    "format_sse"
]
