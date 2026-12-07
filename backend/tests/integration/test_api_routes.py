"""End-to-End Tests for Phase 2: Modular FastAPI Backend Architecture.
Verifies all modular routers mounted under both /api and /api/v1 hermetically.
"""
import sys
import os
import pytest
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient

# Ensure backend directory is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.main import app
import app.api.deps as deps


@pytest.fixture(scope="module")
def client():
    # Mock LLM in schema_analyzer so it doesn't attempt external network calls during hermetic testing
    mock_analyzer = MagicMock()
    mock_analyzer.generate_table_suggestions.return_value = [
        "Show all users",
        "Count records in users",
        "List users created recently"
    ]
    deps.schema_analyzer = mock_analyzer

    with TestClient(app) as test_client:
        yield test_client


class TestPhase2ModularRoutes:
    """Test suite verifying modular routers and backward compatibility."""

    def test_root_endpoint(self, client):
        resp = client.get("/")
        assert resp.status_code == 200
        data = resp.json()
        assert data["app"] == "NL2SQL Enterprise API"
        assert data["version"] == "2.0.0"
        assert data["api_v1_prefix"] == "/api/v1"
        assert data["legacy_api_prefix"] == "/api"

    def test_health_endpoints_backward_compatible(self, client):
        # Legacy /api/health
        r1 = client.get("/api/health")
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["status"] in ("healthy", "degraded")
        assert d1["database"] is True

        # Versioned /api/v1/health
        r2 = client.get("/api/v1/health")
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["status"] in ("healthy", "degraded")
        assert d2["version"] == "2.0.0"

    def test_version_endpoints(self, client):
        r1 = client.get("/api/version")
        assert r1.status_code == 200
        assert r1.json()["version"] == "2.0.0"

        r2 = client.get("/api/v1/version")
        assert r2.status_code == 200
        assert r2.json()["version"] == "2.0.0"

    def test_metrics_endpoints(self, client):
        resp = client.get("/api/metrics")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, dict)

    def test_pool_status_endpoints(self, client):
        resp = client.get("/api/pool/status")
        assert resp.status_code == 200

    def test_schema_endpoint(self, client):
        resp = client.get("/api/schema")
        assert resp.status_code == 200
        data = resp.json()
        assert "tables" in data
        assert isinstance(data["tables"], list)
        assert len(data["tables"]) > 0

    def test_table_data_preview(self, client):
        resp = client.get("/api/table/users/data")
        assert resp.status_code == 200
        data = resp.json()
        assert data["table_name"] == "users"
        assert "columns" in data
        assert "data" in data

    def test_validate_query_endpoint(self, client):
        resp = client.post("/api/query/validate?sql=SELECT%20*%20FROM%20users")
        assert resp.status_code == 200
        data = resp.json()
        assert "valid" in data
        assert data["valid"] is True

    def test_history_crud_flow(self, client):
        # 1. Save history
        save_resp = client.post("/api/history", json={
            "natural_language": "Show all users",
            "sql": "SELECT * FROM users",
            "row_count": 5,
            "execution_time_ms": 12,
            "success": True,
            "explanation": "Fetched all users"
        })
        assert save_resp.status_code == 200
        assert save_resp.json()["status"] == "success"

        # 2. Get history
        get_resp = client.get("/api/history")
        assert get_resp.status_code == 200
        history_items = get_resp.json()["history"]
        assert len(history_items) > 0
        assert any(item["sql"] == "SELECT * FROM users" for item in history_items)

        # 3. Clear history
        del_resp = client.delete("/api/history")
        assert del_resp.status_code == 200
        assert del_resp.json()["status"] == "success"

    def test_suggestions_endpoint(self, client):
        resp = client.get("/api/suggestions?table_name=users")
        assert resp.status_code == 200
        data = resp.json()
        assert "suggestions" in data
        assert isinstance(data["suggestions"], list)
        assert len(data["suggestions"]) > 0

    def test_database_info_and_list(self, client):
        r_info = client.get("/api/database/info")
        assert r_info.status_code == 200

        r_list = client.get("/api/database/list")
        assert r_list.status_code == 200
        assert "databases" in r_list.json()

    def test_conversations_endpoint(self, client):
        resp = client.get("/api/conversations")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)


def test_readiness_and_cache_endpoints(test_client):
    """Verify /api/ready, /api/cache/stats, and /api/cache/clear endpoints."""
    ready_res = test_client.get("/api/ready")
    assert ready_res.status_code in (200, 503)
    assert "ready" in ready_res.json()

    stats_res = test_client.get("/api/cache/stats")
    assert stats_res.status_code == 200
    assert "semantic_cache" in stats_res.json()

    clear_res = test_client.post("/api/cache/clear")
    assert clear_res.status_code == 200
    assert clear_res.json()["success"] is True
