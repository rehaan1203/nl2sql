"""Multi-tenant session isolation integration tests."""
import sqlite3
import tempfile
import os


def test_multi_session_active_db_isolation(test_client):
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
        tmp_db = tf.name
    conn = sqlite3.connect(tmp_db)
    conn.execute("CREATE TABLE tenant_a_tbl (id INT, label TEXT)")
    conn.execute("INSERT INTO tenant_a_tbl VALUES (1, 'alpha')")
    conn.commit()
    conn.close()

    try:
        with test_client:
            with open(tmp_db, "rb") as f:
                up = test_client.post(
                    "/api/database/upload",
                    files={"file": ("tenant_a.db", f, "application/octet-stream")},
                    headers={"X-Session-ID": "tenant_session_A"},
                )
            assert up.status_code == 200
            file_hash = up.json()["file_hash"]

            # Session A sees tenant_a_tbl
            res_a = test_client.get("/api/schema", headers={"X-Session-ID": "tenant_session_A"})
            assert res_a.status_code == 200, res_a.text
            assert [t["name"] for t in res_a.json()["tables"]] == ["tenant_a_tbl"]

            # Session B still sees default schema
            res_b = test_client.get("/api/schema", headers={"X-Session-ID": "tenant_session_B"})
            assert res_b.status_code == 200, res_b.text
            assert "users" in [t["name"] for t in res_b.json()["tables"]]

            # Cleanup Session A
            del_res = test_client.delete(f"/api/database/{file_hash}", headers={"X-Session-ID": "tenant_session_A"})
            assert del_res.status_code == 200
    finally:
        if os.path.exists(tmp_db):
            os.unlink(tmp_db)
