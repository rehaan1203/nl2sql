"""Unit tests for CRAGEvaluator."""
from app.rag.crag_evaluator import CRAGEvaluator
from app.rag.models import CRAGGradeStatus


def test_crag_evaluator_grades_confidence():
    evaluator = CRAGEvaluator()
    grade = evaluator.evaluate("Show users", ["users"], {"users": ["id", "name"]})
    assert isinstance(grade.status, CRAGGradeStatus)
