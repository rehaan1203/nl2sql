"""Pydantic schemas and domain models for the 6-Stage NL2SQL CRAG Knowledge Engine."""
from enum import Enum
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


class ChunkType(str, Enum):
    TABLE = "table"
    COLUMN = "column"
    RELATIONSHIP = "relationship"
    SAMPLE_VALUE = "sample_value"


class SchemaChunk(BaseModel):
    """Granular database schema chunk for hybrid search (dense + BM25)."""
    id: str = Field(..., description="Unique chunk slug, e.g. 'table:users' or 'col:orders.total'")
    table_name: str = Field(..., description="Table name")
    column_name: Optional[str] = Field(None, description="Column name if column-level chunk")
    chunk_type: ChunkType = Field(default=ChunkType.TABLE)
    content: str = Field(..., description="Text representation for lexical and dense indexing")
    data_type: Optional[str] = Field(None, description="SQL column type if applicable")
    is_primary_key: bool = Field(default=False)
    foreign_key_to: Optional[str] = Field(None, description="Target table.column for foreign keys")
    sample_values: List[str] = Field(default_factory=list, description="Top distinct categorical values")
    metadata: Dict[str, Any] = Field(default_factory=dict)


class RetrievedChunk(BaseModel):
    """A scored schema chunk returned by lexical, dense, or hybrid retrieval."""
    chunk: SchemaChunk
    score: float = Field(..., description="Relevance score or RRF merged rank score")
    rank: int = Field(default=1)
    modality: str = Field(default="hybrid_rrf", description="'bm25', 'dense', or 'hybrid_rrf'")


class JoinEdge(BaseModel):
    """Foreign key join relationship between two tables."""
    source_table: str
    target_table: str
    source_column: str
    target_column: str
    join_type: str = Field(default="INNER JOIN")
    join_clause: str = Field(..., description="e.g. 'orders.user_id = users.id'")


class JoinPath(BaseModel):
    """Calculated shortest join path connecting two or more tables."""
    tables: List[str] = Field(..., description="Ordered table sequence")
    edges: List[JoinEdge] = Field(default_factory=list)
    sql_join_clause: str = Field(..., description="Complete generated SQL JOIN block")
    hop_count: int = Field(default=1)


class CRAGGradeStatus(str, Enum):
    CORRECT = "correct"
    AMBIGUOUS = "ambiguous"
    INCORRECT = "incorrect"


class CRAGGrade(BaseModel):
    """Corrective RAG evaluation assessing retrieval sufficiency."""
    status: CRAGGradeStatus = Field(default=CRAGGradeStatus.CORRECT)
    confidence_score: float = Field(..., ge=0.0, le=1.0)
    matched_tables: List[str] = Field(default_factory=list)
    missing_tables: List[str] = Field(default_factory=list)
    suggested_joins: List[JoinPath] = Field(default_factory=list)
    reasoning: str = Field(default="")

    @property
    def confidence(self) -> float:
        return self.confidence_score


class SemanticCacheEntry(BaseModel):
    """Semantic vector query cache record."""
    query_text: str
    embedding: List[float]
    sql: str
    db_context: str = Field(default="default", description="Database identifier/hash or 'default'")
    tables_used: List[str] = Field(default_factory=list)
    hit_count: int = Field(default=0)
    created_at: float = Field(...)
    similarity: float = Field(default=1.0)


class CompressedSchemaContext(BaseModel):
    """Contextually compressed schema context ready for SQL generator."""
    tables: List[str] = Field(default_factory=list)
    columns_by_table: Dict[str, List[str]] = Field(default_factory=dict)
    schema_prompt_text: str = Field(..., description="Optimized, pruned schema text for LLM prompt")
    join_recommendations: List[str] = Field(default_factory=list)
    sample_values_context: Dict[str, List[str]] = Field(default_factory=dict)
    crag_grade: Optional[CRAGGrade] = None
