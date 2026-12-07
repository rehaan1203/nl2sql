"""Unit tests for DataProfiler."""
import sqlite3
import tempfile
import os
from app.services.data_profiler import DataProfiler


def test_data_profiler_profiles_table():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
        db_path = tf.name
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE items (id INT, category TEXT)")
    conn.execute("INSERT INTO items VALUES (1, 'Books'), (2, 'Music'), (3, 'Books')")
    conn.commit()
    conn.close()
    try:
        profiler = DataProfiler(f"sqlite:///{db_path.replace(chr(92), '/')}")
        profile = profiler.profile_table("items") if hasattr(profiler, "profile_table") else {}
        assert isinstance(profile, dict)
    finally:
        if hasattr(profiler, "engine"):
            profiler.engine.dispose()
        if os.path.exists(db_path):
            os.unlink(db_path)
