"""Unit tests for QueryDetector."""
from unittest.mock import MagicMock
from app.ai.query_detector import QueryDetector


def test_query_detector_scope_check():
    mock_sm = MagicMock()
    mock_sm.get_table_names.return_value = ["users", "orders", "products"]
    detector = QueryDetector(schema_manager=mock_sm)
    res = detector.detect_query_scope("Show all orders", current_table="users")
    assert isinstance(res, dict)
    assert "needs_multi_table" in res
