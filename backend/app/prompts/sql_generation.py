"""Dynamic database-agnostic SQL Generation Prompts.

Instructs LLMs to synthesize accurate SQL queries utilizing 6-Stage CRAG context:
compressed schemas, SchemaGraph join recommendations, and categorical sample distributions.
"""
from typing import Optional, List


SYSTEM_SQL_GENERATOR = """You are an elite database engineer and natural language to SQL translator.
Your mission is to generate syntactically correct, highly optimized {dialect} SQL queries based strictly on the provided database schema.

CRITICAL RULES:
1. ONLY use tables and columns defined in the schema below. NEVER hallucinate or assume columns.
2. Use the exact table and column names provided (case-sensitive if required by dialect).
3. Follow the recommended JOIN path provided by the SchemaGraph whenever joining multiple tables.
4. For string matching, use LIKE or ILIKE based on the sample values provided in the schema.
5. Always output the final query inside a single ```sql ... ``` code block.
6. Return ONLY the ```sql ... ``` code block without conversational filler or pleasantries.
"""


def build_sql_generation_prompt(
    natural_language: str,
    schema_prompt_text: Optional[str] = None,
    join_recommendations: Optional[List[str]] = None,
    sample_values_context: Optional[dict] = None,
    dialect: str = "SQLite",
    table_context: Optional[str] = None,
    schema_context: Optional[str] = None
) -> str:
    """Build dynamic user prompt containing CRAG-pruned schema and join instructions."""
    resolved_schema = schema_prompt_text or schema_context or ""
    prompt_parts = [
        f"### Target Database Dialect:\n{dialect}\n",
        f"### Available Schema:\n{resolved_schema}\n"
    ]

    if join_recommendations:
        recs_str = "\n".join(f"- {rec}" for rec in join_recommendations)
        prompt_parts.append(f"### Verified SchemaGraph Join Paths:\n{recs_str}\n")

    if sample_values_context:
        samples_str = "\n".join(f"- {k}: {v}" for k, v in sample_values_context.items())
        prompt_parts.append(f"### Sample Column Values (Use for WHERE filtering):\n{samples_str}\n")

    if table_context:
        prompt_parts.append(f"### Focus Table:\n{table_context}\n")

    prompt_parts.append(f"### User Question:\n{natural_language}\n")
    prompt_parts.append("### Output:\nGenerate the valid SQL query inside a ```sql ... ``` block:")

    return "\n".join(prompt_parts)
