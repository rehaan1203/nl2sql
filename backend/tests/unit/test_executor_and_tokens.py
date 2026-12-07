"""Extreme and boundary unit tests for SafeExecutor and TokenTracker."""
import pytest
from app.services.safe_executor import SafeExecutor
from app.utils.token_tracker import TokenTracker


@pytest.mark.parametrize("sql,expected", [
    ('SELECT * FROM "order_details"', "order_details"),
    ("SELECT * FROM [sales_2024]", "sales_2024"),
    ("SELECT * FROM `user_logs`", "user_logs"),
    ("DROP TABLE IF EXISTS users", "users"),
    ('DROP TABLE IF EXISTS "users"', "users"),
    ("CREATE TABLE IF NOT EXISTS items (id INT)", "items"),
    ('ALTER TABLE "orders" ADD COLUMN note TEXT', "orders"),
    ("DELETE FROM archived_rows WHERE id = 1", "archived_rows"),
])
def test_safe_executor_table_extraction_matrix(sql, expected):
    executor = SafeExecutor("sqlite:///:memory:")
    assert executor._extract_table_name(sql) == expected


@pytest.mark.parametrize("prompt_tok,comp_tok,model,op", [
    (0, 0, "groq", "sql_generation"),
    (150, 45, "llama-3.3-70b-versatile", "sql_generation"),
    (2000, 300, "mistral-small-latest", "sql_critic"),
    (50, 10, "gemini-2.0-flash", "explanation"),
])
def test_token_tracker_parametrized(prompt_tok, comp_tok, model, op):
    tracker = TokenTracker()
    entry = tracker.log_usage(prompt_tok, comp_tok, model=model, operation=op)
    assert entry["total_tokens"] == prompt_tok + comp_tok
    stats = tracker.get_stats()
    assert stats["total_tokens"] == prompt_tok + comp_tok
    assert stats["by_model"][model]["requests"] == 1
    assert stats["by_operation"][op]["requests"] == 1
