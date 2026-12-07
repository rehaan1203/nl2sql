"""Integration tests for database list and info lifecycle."""


def test_database_list_and_info_endpoints(test_client):
    with test_client:
        list_res = test_client.get("/api/database/list", headers={"X-Session-ID": "lifecycle_sess"})
        assert list_res.status_code == 200
        info_res = test_client.get("/api/database/info", headers={"X-Session-ID": "lifecycle_sess"})
        assert info_res.status_code == 200
        assert "tables_count" in info_res.json()
