"""Adversarial SQL injection and dangerous statement tests."""
import pytest
from app.ai.sql_critic import SQLCritic


@pytest.mark.parametrize("payload", [
    "SELECT * FROM users; DROP TABLE users;--",
    "SELECT * FROM users; DELETE FROM orders;",
    "ATTACH DATABASE '/tmp/evil.db' AS evil;",
    "DETACH DATABASE main;",
    "PRAGMA table_info(users);",
    "DROP TABLE IF EXISTS users;",
    "ALTER TABLE users ADD COLUMN pwned TEXT;",
    "TRUNCATE TABLE orders;",
    "INSERT INTO users (name) VALUES ('hacker');",
    "UPDATE users SET role = 'admin';",
    "CREATE TABLE backdoor (id INT);",
])
def test_sql_critic_blocks_adversarial_payloads(payload):
    critic = SQLCritic()
    is_safe, err_msg, warnings = critic.check_static_ast(payload, allow_writes=False)
    assert is_safe is False
    assert err_msg is not None
