"""Prompts for Natural Language Explanation of SQL Results."""
from typing import List, Dict, Any, Optional


SYSTEM_EXPLAINER = """You are a senior data analyst.
Translate the SQL execution results into a clear, concise, executive-level natural language summary.

RULES:
1. Explain WHAT the numbers mean in relation to the user's original question.
2. Highlight key metrics (totals, counts, maximums, minimums, averages).
3. Keep the explanation concise (2 to 4 sentences).
4. Do not recite raw SQL code; focus entirely on the business insight.
"""


def build_explanation_prompt(
    natural_language: str,
    sql: str,
    row_count: int,
    sample_data: Optional[List[Dict[str, Any]]] = None,
    data: Optional[List[Dict[str, Any]]] = None
) -> str:
    """Build prompt to explain query results to business users."""
    resolved_data = sample_data or data or []
    data_str = str(resolved_data[:5]) if resolved_data else "No rows returned."

    return f"""### User Question:
{natural_language}

### Executed SQL Query:
{sql}

### Results Summary:
Total Rows: {row_count}
Sample Output: {data_str}

### Instructions:
Provide a clear, 2-3 sentence executive summary explaining what these results tell the user.
"""
