"""Unit tests for RedisClient in-memory fallback and session CRUD."""
from app.services.redis_client import RedisClient


def test_redis_client_session_and_active_db_lifecycle():
    client = RedisClient()
    sid = "unit_redis_sess"
    client.set_active_database(sid, "hash_123")
    assert client.get_active_database(sid) == "hash_123"
    client.delete_active_database(sid)
    assert client.get_active_database(sid) is None
