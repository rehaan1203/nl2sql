"""Unit tests for ContextualCompressor."""
from app.rag.compressor import ContextualCompressor


def test_compressor_respects_prompt_budget():
    tables_data = {
        "users": {"columns": ["id", "name"], "row_count": 5}
    }
    compressor = ContextualCompressor()
    ctx = compressor.compress("Show users", tables_data)
    assert len(ctx.schema_prompt_text) <= 4000
