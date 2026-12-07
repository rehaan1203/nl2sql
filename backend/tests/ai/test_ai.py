"""Hermetic Unit & Integration Tests for Phase 4: Multi-Model AI Engine & SQL Critic."""
import sys
import os
import sqlite3
import pytest
from unittest.mock import MagicMock, patch

# Ensure backend root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.ai.client import GenAIClient, _is_retryable_error
from app.ai.sql_critic import SQLCritic, CriticResult
from app.prompts import (
    SYSTEM_SQL_GENERATOR,
    build_sql_generation_prompt,
    SYSTEM_SQL_CRITIC,
    build_sql_autofix_prompt,
    SYSTEM_EXPLAINER,
    build_explanation_prompt,
    SYSTEM_SUGGESTIONS,
    build_suggestions_prompt
)


@pytest.fixture
def temp_test_sqlite_db(tmp_path):
    """Creates a temporary hermetic SQLite database with users and orders tables."""
    db_file = tmp_path / "test_critic.db"
    conn = sqlite3.connect(str(db_file))
    cursor = conn.cursor()
    cursor.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, email TEXT, tier TEXT);")
    cursor.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, user_id INTEGER, amount REAL, created_at TEXT);")
    cursor.execute("INSERT INTO users VALUES (1, 'Alice', 'alice@test.com', 'VIP');")
    cursor.execute("INSERT INTO orders VALUES (101, 1, 99.5, '2025-01-01');")
    conn.commit()
    conn.close()
    return str(db_file)


class TestPhase4AIEngine:
    """Test suite covering GenAI Client Multiplexer, Prompt Catalog, and Two-Tier SQL Critic."""

    # -------------------------------------------------------------
    # 1. GenAI Client Tests
    # -------------------------------------------------------------
    def test_sql_code_extraction(self):
        client = GenAIClient()

        # Markdown fenced SQL
        raw1 = "```sql\nSELECT * FROM users WHERE tier = 'VIP';\n```"
        assert client.extract_sql_code(raw1) == "SELECT * FROM users WHERE tier = 'VIP';"

        # Markdown without lang tag
        raw2 = "```\nSELECT COUNT(*) FROM orders;\n```"
        assert client.extract_sql_code(raw2) == "SELECT COUNT(*) FROM orders;"

        # Raw query with leading comments
        raw3 = "-- Generated query\nSELECT id, name FROM users;"
        assert "SELECT id, name FROM users;" in client.extract_sql_code(raw3)

    def test_tenacity_retryable_error_filter(self):
        assert _is_retryable_error(Exception("429 Too Many Requests")) is True
        assert _is_retryable_error(Exception("rate limit exceeded")) is True
        assert _is_retryable_error(Exception("socket timeout")) is True
        assert _is_retryable_error(Exception("Syntax error at line 1")) is False
        assert _is_retryable_error(ValueError("Invalid argument")) is False

    def test_genai_client_deterministic_fallback(self):
        client = GenAIClient()
        # Force mock fallback by asking count query
        out = client.generate_sql("count all users in the system")
        assert "SELECT COUNT(*)" in out or "SELECT" in out

    # -------------------------------------------------------------
    # 2. Prompt Catalog Tests
    # -------------------------------------------------------------
    def test_prompt_builders(self):
        # 1. SQL Generation prompt
        gen_prompt = build_sql_generation_prompt(
            natural_language="Find VIP users",
            schema_prompt_text="TABLE users (id [PK], tier, name)",
            join_recommendations=["JOIN orders ON users.id = orders.user_id"],
            dialect="SQLite"
        )
        assert "Find VIP users" in gen_prompt
        assert "TABLE users" in gen_prompt
        assert "JOIN orders" in gen_prompt

        # 2. SQL Critic Autofix prompt
        fix_prompt = build_sql_autofix_prompt(
            natural_language="Count users",
            failed_sql="SELECT count(*) FROM non_existent_table",
            error_message="no such table: non_existent_table",
            schema_prompt_text="TABLE users (id [PK])"
        )
        assert "no such table: non_existent_table" in fix_prompt
        assert "SELECT count(*) FROM non_existent_table" in fix_prompt

        # 3. Explanation prompt
        expl_prompt = build_explanation_prompt(
            natural_language="Count users",
            sql="SELECT COUNT(*) FROM users;",
            row_count=1,
            sample_data=[{"count": 42}]
        )
        assert "Count users" in expl_prompt
        assert "42" in expl_prompt

        # 4. Suggestions prompt
        sug_prompt = build_suggestions_prompt(
            table_name="orders",
            columns=["id", "amount", "status"],
            sample_values={"status": ["completed", "refunded"]}
        )
        assert "orders" in sug_prompt
        assert "status" in sug_prompt
        assert "completed" in sug_prompt

    # -------------------------------------------------------------
    # 3. Two-Tier SQL Critic Tests
    # -------------------------------------------------------------
    def test_sql_critic_tier1_ast_safety(self):
        critic = SQLCritic()

        # Valid SELECT passes
        ok, err, _ = critic.check_static_ast("SELECT * FROM users WHERE id = 1;", allow_writes=False)
        assert ok is True
        assert err is None

        # Forbidden destructive DDL blocked in read-only mode
        ok_drop, err_drop, _ = critic.check_static_ast("DROP TABLE users;", allow_writes=False)
        assert ok_drop is False
        assert "Unauthorized operation" in err_drop or "forbidden" in err_drop

        # UPDATE without WHERE blocked as hazardous
        ok_upd, err_upd, _ = critic.check_static_ast("UPDATE users SET tier = 'VIP';", allow_writes=True)
        assert ok_upd is False
        assert "WHERE clause" in err_upd

        # UPDATE with WHERE passes
        ok_upd_ok, _, _ = critic.check_static_ast("UPDATE users SET tier = 'VIP' WHERE id = 1;", allow_writes=True)
        assert ok_upd_ok is True

    def test_sql_critic_tier2_explain_query_plan(self, temp_test_sqlite_db):
        critic = SQLCritic()

        # 1. Valid SQL passes EXPLAIN QUERY PLAN dry-run
        valid_sql = "SELECT users.name, orders.amount FROM users JOIN orders ON users.id = orders.user_id;"
        ok1, err1 = critic.check_engine_explain_plan(valid_sql, temp_test_sqlite_db)
        assert ok1 is True
        assert err1 is None

        # 2. Invalid column fails EXPLAIN QUERY PLAN dry-run
        invalid_col_sql = "SELECT non_existent_column FROM users;"
        ok2, err2 = critic.check_engine_explain_plan(invalid_col_sql, temp_test_sqlite_db)
        assert ok2 is False
        assert "no such column" in err2.lower()

        # 3. Invalid table fails EXPLAIN QUERY PLAN dry-run
        invalid_table_sql = "SELECT * FROM missing_table;"
        ok3, err3 = critic.check_engine_explain_plan(invalid_table_sql, temp_test_sqlite_db)
        assert ok3 is False
        assert "no such table" in err3.lower()

    def test_sql_critic_self_healing_loop(self, temp_test_sqlite_db):
        # Mock client to simulate self-healing repair
        mock_client = MagicMock()
        # On first repair call, return the corrected SQL
        mock_client.generate_sql.return_value = "SELECT name, email FROM users;"

        critic = SQLCritic(client=mock_client, max_retries=3)

        # Faulty candidate SQL (contains non-existent column 'invalid_column')
        faulty_sql = "SELECT invalid_column FROM users;"
        schema_text = "TABLE users (id [PK], name, email, tier)"

        result = critic.validate_and_heal(
            natural_language="Get user names and emails",
            sql=faulty_sql,
            schema_prompt_text=schema_text,
            db_path_or_url=temp_test_sqlite_db,
            allow_writes=False
        )

        assert result.valid is True
        assert result.auto_fix_applied is True
        assert result.attempts >= 2
        assert result.sql == "SELECT name, email FROM users;"
        assert mock_client.generate_sql.called


def test_token_tracker_breakdowns():
    from app.utils.token_tracker import TokenTracker
    tracker = TokenTracker()
    tracker.log_usage(100, 50, model="llama-3.3-70b", operation="sql_generation")
    tracker.log_usage(200, 80, model="mistral-small", operation="sql_critic")

    stats = tracker.get_stats()
    assert stats["total_requests"] == 2
    assert stats["total_tokens"] == 430
    assert stats["total_prompt_tokens"] == 300
    assert stats["total_completion_tokens"] == 130
    assert stats["by_model"]["llama-3.3-70b"]["total_tokens"] == 150
    assert stats["by_operation"]["sql_critic"]["total_tokens"] == 280


def test_langchain_token_callback_extracts_usage():
    from langchain_core.outputs import LLMResult, Generation
    from app.utils.token_tracker import TokenTracker, LangChainTokenCallback

    tracker = TokenTracker()
    cb = LangChainTokenCallback(operation="agent_sql", tracker=tracker)
    result = LLMResult(
        generations=[[Generation(text="SELECT 1")]],
        llm_output={
            "token_usage": {"prompt_tokens": 120, "completion_tokens": 30},
            "model_name": "mistral-small-latest",
        },
    )
    cb.on_llm_end(result)

    stats = tracker.get_stats()
    assert stats["total_requests"] == 1
    assert stats["total_tokens"] == 150
    assert stats["by_model"]["mistral-small-latest"]["prompt_tokens"] == 120
    assert stats["by_operation"]["agent_sql"]["completion_tokens"] == 30


def test_genai_client_logs_groq_tokens():
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from app.utils.token_tracker import token_tracker
    from app.ai.client import GenAIClient

    token_tracker.reset()
    client = GenAIClient()
    mock_groq = MagicMock()
    mock_groq.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="SELECT * FROM users"))],
        usage=SimpleNamespace(prompt_tokens=90, completion_tokens=20),
    )
    client._groq_client = mock_groq

    out = client.generate("Show all users", operation="sql_generation")
    assert "SELECT * FROM users" in out

    stats = token_tracker.get_stats()
    assert stats["total_requests"] >= 1
    assert stats["by_operation"]["sql_generation"]["total_tokens"] == 110
