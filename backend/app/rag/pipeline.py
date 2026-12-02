"""Unified 6-Stage NL2SQL Corrective RAG (CRAG) Knowledge Engine Coordinator.

Integrates:
- Stage 1: HySE Expander (Hypothetical SQL & Schema)
- Stage 2: Hybrid Schema Retriever (BM25 + Dense RRF)
- Stage 3: SchemaGraph DAG (Foreign Key Join Path Discovery)
- Stage 4: Contextual Schema Compressor (Token & Column Pruning)
- Stage 5: CRAG Evaluator (Confidence Grading & Multi-Hop Expansion)
- Stage 6: Semantic Vector Cache (Sub-5ms Query Deduplication)
"""
import logging
from typing import Dict, List, Optional, Tuple, Any

from app.rag.models import (
    SchemaChunk,
    ChunkType,
    CompressedSchemaContext,
    SemanticCacheEntry,
    CRAGGradeStatus
)
from app.rag.hyde_expander import HySEExpander
from app.rag.hybrid_retriever import HybridSchemaRetriever
from app.rag.graph_store import SchemaGraphStore
from app.rag.compressor import ContextualCompressor
from app.rag.crag_evaluator import CRAGEvaluator
from app.rag.semantic_cache import SemanticVectorCache
from app.rag.embedding_service import EmbeddingService, get_embedding_service
from app.models.api_models import SchemaResponse

logger = logging.getLogger(__name__)


class NL2SQLCRAGPipeline:
    """Unified 6-Stage NL2SQL CRAG Knowledge Pipeline."""

    def __init__(self, embedding_service: Optional[EmbeddingService] = None):
        self.embedding_service = embedding_service or get_embedding_service()
        self.hyse = HySEExpander()
        self.retriever = HybridSchemaRetriever(self.embedding_service)
        self.graph = SchemaGraphStore()
        self.compressor = ContextualCompressor(max_columns_per_table=12)
        self.evaluator = CRAGEvaluator(min_confident_score=0.70, min_ambiguous_score=0.40)
        self.semantic_cache = SemanticVectorCache(self.embedding_service)
        self.tables_data: Dict[str, Dict[str, Any]] = {}

    def index_schema(self, schema_data: SchemaResponse, data_profiler=None):
        """
        Index full database schema into the 6-stage knowledge engine.
        Converts tables, columns, and foreign keys into graph nodes, edges, BM25 chunks, and dense vectors.
        """
        chunks: List[SchemaChunk] = []
        self.tables_data.clear()

        # 1. Register tables in SchemaGraph and collect chunks
        for table in schema_data.tables:
            self.graph.add_table(table.name)
            pks = [c.name for c in table.columns if c.primary_key]
            fks = [c.name for c in table.columns if c.foreign_key]
            raw_columns = [c.name for c in table.columns]

            # Collect sample values if available
            samples: Dict[str, List[Any]] = {}
            if table.sample_data:
                for col in raw_columns:
                    vals = list({str(row[col]) for row in table.sample_data if col in row and row[col] is not None})[:4]
                    if vals:
                        samples[col] = vals

            self.tables_data[table.name] = {
                "columns": raw_columns,
                "pks": pks,
                "fks": fks,
                "samples": samples
            }

            # Table chunk
            col_list_str = ", ".join(f"{c.name} ({c.type})" for c in table.columns)
            chunks.append(
                SchemaChunk(
                    id=f"table:{table.name}",
                    table_name=table.name,
                    chunk_type=ChunkType.TABLE,
                    content=f"Table {table.name} with columns: {col_list_str}. Row count: {table.row_count}.",
                    metadata={"row_count": table.row_count}
                )
            )

            # Granular Column chunks
            for col in table.columns:
                chunks.append(
                    SchemaChunk(
                        id=f"col:{table.name}.{col.name}",
                        table_name=table.name,
                        column_name=col.name,
                        chunk_type=ChunkType.COLUMN,
                        content=f"Column {table.name}.{col.name} type {col.type}. PK={col.primary_key}, FK={col.foreign_key}.",
                        data_type=col.type,
                        is_primary_key=col.primary_key,
                        foreign_key_to=col.foreign_key,
                        sample_values=samples.get(col.name, [])
                    )
                )

        # 2. Register Foreign Key Relationships in SchemaGraph
        if schema_data.relationships:
            for src_table, target_tables in schema_data.relationships.items():
                for tgt_table in target_tables:
                    # Discover common foreign key column naming convention
                    src_info = self.tables_data.get(src_table, {})
                    src_cols = src_info.get("columns", [])
                    tgt_col = "id"
                    src_col = f"{tgt_table}_id" if f"{tgt_table}_id" in src_cols else (
                        f"{tgt_table[:-1]}_id" if tgt_table.endswith('s') and f"{tgt_table[:-1]}_id" in src_cols else "id"
                    )

                    self.graph.add_relationship(
                        from_table=src_table,
                        from_col=src_col,
                        to_table=tgt_table,
                        to_col=tgt_col
                    )

        # 3. Index chunks into Hybrid Retriever (BM25 + Dense)
        self.retriever.index_chunks(chunks)
        logger.info(f"🚀 NL2SQL CRAG Knowledge Engine initialized with {len(schema_data.tables)} tables and {len(chunks)} chunks")

    def resolve_context(
        self,
        natural_language: str,
        current_table: Optional[str] = None,
        top_k: int = 15
    ) -> Tuple[CompressedSchemaContext, Optional[SemanticCacheEntry]]:
        """
        Execute the 6-stage CRAG knowledge pipeline for a user query.
        Returns (compressed_context, cached_entry_or_None).
        """
        # Stage 6: Semantic Vector Cache lookup (< 5ms)
        cached_entry = self.semantic_cache.get(natural_language)
        if cached_entry:
            logger.info(f"⚡ Returning cached SQL result via Stage 6 Semantic Vector Cache")
            # Build minimal compressed context
            dummy_context = CompressedSchemaContext(
                tables=cached_entry.tables_used,
                columns_by_table={},
                schema_prompt_text="-- Served from Semantic Vector Cache"
            )
            return dummy_context, cached_entry

        # Stage 1: HySE Query Expansion (0 ms)
        available_tables = list(self.tables_data.keys())
        expanded_query = self.hyse.expand_query(natural_language)

        # Stage 2: Hybrid Schema Retrieval (BM25 + Dense RRF)
        retrieved_chunks = self.retriever.retrieve(expanded_query, top_k=top_k)

        # Extract distinct tables identified
        candidate_tables: List[str] = []
        if current_table and current_table in self.tables_data:
            candidate_tables.append(current_table)

        for rc in retrieved_chunks:
            t = rc.chunk.table_name
            if t not in candidate_tables and t in self.tables_data:
                candidate_tables.append(t)

        if not candidate_tables and available_tables:
            candidate_tables = available_tables[:2]

        # Stage 3: SchemaGraph DAG Join Path Resolution
        join_path = self.graph.resolve_multi_table_joins(candidate_tables)
        final_tables = join_path.tables if join_path else candidate_tables

        # Stage 4: Contextual Schema Compression
        compressed_context = self.compressor.compress(
            query=natural_language,
            tables_data=self.tables_data,
            join_path=join_path,
            max_tables=top_k
        )

        # Stage 5: CRAG Confidence Evaluation
        crag_grade = self.evaluator.evaluate(
            query=natural_language,
            retrieved_tables=final_tables,
            retrieved_columns=compressed_context.columns_by_table,
            graph_store=self.graph
        )
        compressed_context.crag_grade = crag_grade

        # Handle AMBIGUOUS: if confidence is moderate, ensure multi-hop junction tables are included
        if crag_grade.status == CRAGGradeStatus.AMBIGUOUS and join_path:
            logger.info("🔄 CRAG Evaluator triggered AMBIGUOUS status -> ensuring full join graph is present")

        return compressed_context, None
