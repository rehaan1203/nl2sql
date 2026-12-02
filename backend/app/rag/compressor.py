"""Stage 4: Contextual Schema Compressor for NL2SQL CRAG.

Prunes columns, formats foreign key join hints, and injects categorical
distributions without exceeding LLM prompt token budgets.
"""
import re
import logging
from typing import List, Dict, Set, Optional
from app.rag.models import CompressedSchemaContext, JoinPath

logger = logging.getLogger(__name__)


class ContextualCompressor:
    """Contextual schema compressor and token budget pruner."""

    def __init__(self, max_columns_per_table: int = 12):
        self.max_columns_per_table = max_columns_per_table

    def compress(
        self,
        query: str,
        tables_data: Dict[str, Dict],  # table_name -> {'columns': [...], 'pks': [...], 'fks': [...], 'samples': {...}}
        join_path: Optional[JoinPath] = None,
        max_tables: int = 5
    ) -> CompressedSchemaContext:
        """
        Compress schema down to query-relevant tables and columns.
        Preserves all primary keys, foreign keys, and query-relevant attributes.
        """
        query_tokens = set(re.findall(r'[a-z0-9_]+', query.lower()))

        compressed_tables: List[str] = []
        columns_by_table: Dict[str, List[str]] = {}
        sample_values_context: Dict[str, List[str]] = {}
        schema_lines: List[str] = []

        # Target tables are either from join_path or tables_data keys
        candidate_tables = join_path.tables if join_path else list(tables_data.keys())[:max_tables]

        for table in candidate_tables:
            if table not in tables_data:
                continue

            compressed_tables.append(table)
            t_info = tables_data[table]
            raw_columns = t_info.get("columns", [])
            pks = set(t_info.get("pks", []))
            fks = set(t_info.get("fks", []))
            samples = t_info.get("samples", {})

            # 1. Essential columns (PKs and FKs must never be pruned)
            essential_cols: List[str] = [c for c in raw_columns if c in pks or c in fks]

            # 2. Query-matching columns (matching column name OR sample values)
            matched_cols: List[str] = []
            for col in raw_columns:
                if col not in pks and col not in fks:
                    col_lower = col.lower()
                    col_samples = [str(s).lower() for s in samples.get(col, [])]
                    if (any(tok in col_lower or col_lower in tok for tok in query_tokens) or
                        any(any(tok in s or s in tok for s in col_samples) for tok in query_tokens)):
                        matched_cols.append(col)

            # 3. Fill up to max_columns_per_table with other columns if space permits
            remaining_cols = [c for c in raw_columns if c not in essential_cols and c not in matched_cols]
            budget_left = self.max_columns_per_table - len(essential_cols) - len(matched_cols)
            selected_cols = essential_cols + matched_cols + remaining_cols[:max(0, budget_left)]

            columns_by_table[table] = selected_cols

            # Build table definition string
            col_defs = []
            for col in selected_cols:
                col_def = col
                if col in pks:
                    col_def += " [PK]"
                if col in fks:
                    col_def += " [FK]"
                if col in samples and samples[col]:
                    # Extreme token guard: truncate sample values to max 40 chars each
                    clean_samples = []
                    for s in samples[col][:4]:
                        s_str = str(s).strip()
                        if len(s_str) > 40:
                            s_str = s_str[:37] + "..."
                        clean_samples.append(s_str)
                    sample_values_context[f"{table}.{col}"] = clean_samples
                    col_def += f" (sample: {', '.join(clean_samples)})"
                col_defs.append(col_def)

            schema_lines.append(f"TABLE {table} (\n  " + ",\n  ".join(col_defs) + "\n)")

        schema_prompt_text = "\n\n".join(schema_lines)
        # Cap schema prompt text if it exceeds token safety threshold (approx 1000 tokens / 4000 chars)
        if len(schema_prompt_text) > 4000:
            schema_prompt_text = schema_prompt_text[:3990] + "\n-- [Truncated to preserve LLM token budget]"

        join_recs = []
        if join_path and join_path.sql_join_clause:
            join_recs.append(f"Recommended JOIN: {join_path.sql_join_clause}")

        return CompressedSchemaContext(
            tables=compressed_tables,
            columns_by_table=columns_by_table,
            schema_prompt_text=schema_prompt_text,
            join_recommendations=join_recs,
            sample_values_context=sample_values_context
        )
