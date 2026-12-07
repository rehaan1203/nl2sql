"""Unit tests for OperationDetector."""
import pytest
from app.ai.operation_detector import OperationDetector


@pytest.mark.parametrize("sql,expected_op", [
    ("SELECT * FROM users", "SELECT"),
    ("INSERT INTO users (name) VALUES ('a')", "INSERT"),
    ("UPDATE users SET name='b' WHERE id=1", "UPDATE"),
    ("DELETE FROM users WHERE id=1", "DELETE"),
    ("CREATE TABLE t1 (id INT)", "CREATE"),
    ("DROP TABLE t1", "DROP"),
    ("ALTER TABLE users ADD COLUMN age INT", "ALTER"),
])
def test_operation_detector_classifies_sql(sql, expected_op):
    detector = OperationDetector()
    op = detector.detect_operation_type(sql)
    assert expected_op in str(op).upper()
