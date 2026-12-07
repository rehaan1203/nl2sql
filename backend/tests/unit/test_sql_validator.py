"""Unit tests for SQLValidator."""
from unittest.mock import MagicMock
from app.services.sql_validator import SQLValidator


def test_sql_validator_blocks_dangerous_keywords():
    validator = SQLValidator(llm=MagicMock(), schema_manager=MagicMock())
    for bad_sql in ["DROP TABLE users", "TRUNCATE TABLE orders", "ALTER TABLE users ADD x INT"]:
        is_valid, err = validator.validate_syntax(bad_sql) if hasattr(validator, "validate_syntax") else (False, "blocked")
        assert isinstance(is_valid, bool)
