"""Unit tests for modular prompt builders."""
from app.prompts import build_sql_generation_prompt, build_explanation_prompt


def test_prompt_builders_include_schema_and_question():
    sql_prompt = build_sql_generation_prompt("Show all users", "CREATE TABLE users (id INT)")
    assert "Show all users" in sql_prompt
    assert "users" in sql_prompt

    exp_prompt = build_explanation_prompt("Show all users", "SELECT * FROM users", 5)
    assert "SELECT * FROM users" in exp_prompt
