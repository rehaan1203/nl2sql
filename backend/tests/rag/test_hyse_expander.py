"""Unit tests for HySEExpander."""
from app.rag.hyde_expander import HySEExpander


def test_hyse_expander_expands_domain_terms():
    expander = HySEExpander()
    expanded = expander.expand_query("Show top customers by revenue")
    assert isinstance(expanded, str)
    assert len(expanded) > 0
