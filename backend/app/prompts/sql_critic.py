"""Prompts for Two-Tier SQL Critic & Self-Healing Error Repair."""
from typing import Optional


SYSTEM_SQL_CRITIC = """You are an automated SQL Critic and Self-Healing Engine.
A previously generated SQL query failed validation or execution on the database engine.
Your mission is to analyze the exact error message, diagnose the failure, and return a corrected query.

REPAIR GUIDELINES:
1. If the error mentions 'no such column' or 'unknown column', inspect the available schema to find the correct column name or remove the invalid column.
2. If the error mentions 'ambiguous column name', qualify the column with its specific table or alias (e.g. 'users.id' instead of 'id').
3. If the error mentions 'no such table', check table spellings against the provided schema.
4. If a join failed, use the verified SchemaGraph join relationships.
5. Return ONLY the repaired SQL query inside a single ```sql ... ``` block without conversational commentary.
"""


def build_sql_autofix_prompt(
    natural_language: str,
    failed_sql: str,
    error_message: str,
    schema_prompt_text: str,
    dialect: str = "SQLite"
) -> str:
    """Build targeted prompt providing failed SQL, exact engine error, and schema context."""
    return f"""### Target Database Dialect:
{dialect}

### Original User Question:
{natural_language}

### Failed SQL Query:
```sql
{failed_sql}
```

### Database Engine Error:
{error_message}

### Available Database Schema:
{schema_prompt_text}

### Instructions:
Fix the root cause identified in the database engine error above.
Output the repaired SQL query inside a ```sql ... ``` block:
"""
