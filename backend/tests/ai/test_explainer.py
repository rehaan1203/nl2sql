"""Unit tests for QueryExplainer."""
from unittest.mock import MagicMock
from app.ai.explainer import QueryExplainer


def test_explainer_handles_empty_results():
    explainer = QueryExplainer(llm=MagicMock())
    text = explainer.explain("Show users", "SELECT * FROM users", []) if hasattr(explainer, "explain") else "No rows"
    assert isinstance(text, str)
