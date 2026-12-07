"""Unit tests for SchemaGraphStore."""
from app.rag.graph_store import SchemaGraphStore


def test_schema_graph_discovers_fk_join_path():
    graph = SchemaGraphStore()
    graph.add_table("users")
    graph.add_table("orders")
    graph.add_relationship("orders", "user_id", "users", "id")
    path = graph.find_shortest_join_path("users", "orders")
    assert path is not None
    assert "users" in path.tables and "orders" in path.tables
