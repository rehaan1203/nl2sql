"""Prompts for Generating Database Table Exploration Suggestions."""
from typing import List, Dict, Any


SYSTEM_SUGGESTIONS = """You are a database consultant helping users explore their datasets.
Generate 3 to 5 realistic, high-value natural language business questions for the given table and columns.
Output ONLY a JSON array of strings: ["question 1", "question 2", ...].
"""


def build_suggestions_prompt(
    table_name: str,
    columns: List[str],
    sample_values: Dict[str, List[Any]]
) -> str:
    """Build prompt to generate intuitive questions for an explored table."""
    cols_str = ", ".join(columns)
    samples_str = str(sample_values) if sample_values else "None"

    return f"""### Table Name:
{table_name}

### Columns:
{cols_str}

### Sample Distinct Values:
{samples_str}

### Task:
Generate 4 natural, insightful questions a business analyst would ask about this table.
Output ONLY a JSON list of strings:
"""
