"""Security tests for database file upload validation."""
import pytest


@pytest.mark.parametrize("filename", ["evil.exe", "script.py", "archive.zip", "notes.txt", "data.csv"])
def test_upload_rejects_disallowed_extensions(test_client, filename):
    res = test_client.post(
        "/api/database/upload",
        files={"file": (filename, b"not a sqlite db", "application/octet-stream")},
        headers={"X-Session-ID": "sec_upload_sess"},
    )
    assert res.status_code == 400
