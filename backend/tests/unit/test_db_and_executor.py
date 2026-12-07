"""Tests verifying the cross-department audit remediations."""
import pytest
from app.services.safe_executor import SafeExecutor
from app.services.redis_client import RedisClient
import app.api.deps as deps
from app.services.schema_manager import SchemaManager


def test_safe_executor_extract_table_name_with_quotes_and_if_exists():
    """Ensure SafeExecutor accurately extracts table names with quotes and IF [NOT] EXISTS clauses."""
    executor = SafeExecutor("sqlite:///:memory:")

    # DROP TABLE variants
    assert executor._extract_table_name("DROP TABLE IF EXISTS users") == "users"
    assert executor._extract_table_name('DROP TABLE IF EXISTS "users"') == "users"
    assert executor._extract_table_name('DROP TABLE IF EXISTS `user_accounts`') == "user_accounts"
    assert executor._extract_table_name("DROP TABLE IF EXISTS [user_profiles]") == "user_profiles"
    assert executor._extract_table_name("DROP TABLE customers") == "customers"
    assert executor._extract_table_name('DROP TABLE "orders"') == "orders"

    # CREATE TABLE variants
    assert executor._extract_table_name("CREATE TABLE IF NOT EXISTS products (id INT)") == "products"
    assert executor._extract_table_name('CREATE TABLE IF NOT EXISTS "inventory" (id INT)') == "inventory"
    assert executor._extract_table_name("CREATE TABLE sales (id INT)") == "sales"
    assert executor._extract_table_name('CREATE TABLE [transactions] (id INT)') == "transactions"

    # ALTER / DML variants
    assert executor._extract_table_name('ALTER TABLE "customers" ADD COLUMN age INT') == "customers"
    assert executor._extract_table_name('SELECT * FROM "orders"') == "orders"
    assert executor._extract_table_name('DELETE FROM "archived_logs"') == "archived_logs"


def test_redis_client_delete_active_database():
    """Ensure delete_active_database removes the active session pointer in memory and Redis."""
    client = RedisClient()
    session_id = "test_audit_session_123"

    # Set active db
    client.set_active_database(session_id, "hash_abc_123")
    assert client.get_active_database(session_id) == "hash_abc_123"

    # Delete active db
    client.delete_active_database(session_id)
    assert client.get_active_database(session_id) is None


def test_session_db_context_registers_and_disposes():
    """Ensure SessionDBContext safely extracts uploaded DB, registers resources, and disposes them without WinError 32."""
    import sqlite3
    import tempfile
    import os

    # Create temporary sqlite file bytes
    with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
        tmp_name = f.name
        conn = sqlite3.connect(tmp_name)
        conn.execute("CREATE TABLE test_tbl (id INT, val TEXT)")
        conn.execute("INSERT INTO test_tbl VALUES (1, 'hello')")
        conn.commit()
        conn.close()

    with open(tmp_name, 'rb') as f:
        file_bytes = f.read()
    os.unlink(tmp_name)

    session_id = "test_cleanup_session"
    file_hash = deps.redis_client.store_uploaded_file(session_id, file_bytes, "test.db")
    deps.redis_client.set_active_database(session_id, file_hash)

    temp_path_used = None
    with deps.get_session_db_context(session_id) as ctx:
        assert ctx.is_temp is True
        assert ctx.temp_path is not None
        temp_path_used = ctx.temp_path
        assert os.path.exists(temp_path_used)

        executor = ctx.register(SafeExecutor(ctx.db_url))
        res = executor.execute("SELECT * FROM test_tbl")
        assert res["success"] is True
        assert len(res["data"]) == 1
        assert res["data"][0]["val"] == "hello"

    # After exiting context, resources are cleanly disposed and temp file is unlinked!
    assert len(ctx._resources) == 0
    assert not os.path.exists(temp_path_used)
