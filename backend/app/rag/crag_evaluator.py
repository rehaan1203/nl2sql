"""Stage 5: Corrective RAG (CRAG) Evaluator for NL2SQL.

Grades retrieval confidence and detects missing bridge tables or ambiguous columns.
Determines whether to proceed directly, expand join hops, or flag missing schema elements.
"""
import re
import logging
from typing import List, Dict, Set, Optional

from app.rag.models import CRAGGrade, CRAGGradeStatus, JoinPath
from app.rag.graph_store import SchemaGraphStore

logger = logging.getLogger(__name__)


class CRAGEvaluator:
    """Corrective RAG Evaluator assessing retrieved schema sufficiency."""

    def __init__(self, min_confident_score: float = 0.70, min_ambiguous_score: float = 0.40):
        self.min_confident_score = min_confident_score
        self.min_ambiguous_score = min_ambiguous_score

    def evaluate(
        self,
        query: str,
        retrieved_tables: List[str],
        retrieved_columns: Dict[str, List[str]],
        graph_store: Optional[SchemaGraphStore] = None
    ) -> CRAGGrade:
        """
        Evaluate if retrieved tables and columns are sufficient to answer the query.
        Returns CRAGGrade with confidence score, status, and suggested joins.
        """
        if not retrieved_tables:
            return CRAGGrade(
                status=CRAGGradeStatus.INCORRECT,
                confidence_score=0.1,
                matched_tables=[],
                missing_tables=[],
                reasoning="No database tables retrieved for query."
            )

        query_tokens = set(re.findall(r'[a-z0-9_]+', query.lower()))

        # 1. Table Match Score (Weight: 0.45)
        # Check if table names or singular stems appear in query tokens
        matched_tables: List[str] = []
        for t in retrieved_tables:
            t_lower = t.lower()
            if t_lower in query_tokens or (t_lower.endswith('s') and t_lower[:-1] in query_tokens):
                matched_tables.append(t)

        table_coverage = (len(matched_tables) / max(len(retrieved_tables), 1)) if retrieved_tables else 0.0
        # If query has generic keywords and tables are retrieved, grant baseline coverage
        table_score = max(0.4, min(1.0, table_coverage + 0.3)) * 0.45

        # 2. Column Match Score (Weight: 0.35)
        # Check how many query tokens match available columns
        all_cols: Set[str] = set()
        for cols in retrieved_columns.values():
            all_cols.update(c.lower() for c in cols)

        col_matches = sum(1 for tok in query_tokens if tok in all_cols)
        col_score = min(1.0, col_matches / max(len(query_tokens) * 0.3, 1)) * 0.35

        # 3. Join Connectivity Score (Weight: 0.20)
        suggested_joins: List[JoinPath] = []
        join_score = 0.20  # Default full if single table

        if len(retrieved_tables) > 1 and graph_store:
            multi_join = graph_store.resolve_multi_table_joins(retrieved_tables)
            if multi_join and multi_join.edges:
                suggested_joins.append(multi_join)
                join_score = 0.20
            else:
                # Disconnected islands
                join_score = 0.05
                logger.warning(f"⚠️ Tables {retrieved_tables} have no foreign key path connecting them")

        total_confidence = round(min(1.0, table_score + col_score + join_score), 3)

        # Determine CRAG grade status
        if total_confidence >= self.min_confident_score:
            status = CRAGGradeStatus.CORRECT
            reasoning = f"Sufficient schema context retrieved with confidence {total_confidence:.2f}."
        elif total_confidence >= self.min_ambiguous_score:
            status = CRAGGradeStatus.AMBIGUOUS
            reasoning = f"Moderate schema confidence ({total_confidence:.2f}); multi-hop expansion recommended."
        else:
            status = CRAGGradeStatus.INCORRECT
            reasoning = f"Insufficient schema confidence ({total_confidence:.2f}); potential missing entities."

        return CRAGGrade(
            status=status,
            confidence_score=total_confidence,
            matched_tables=retrieved_tables,
            suggested_joins=suggested_joins,
            reasoning=reasoning
        )
