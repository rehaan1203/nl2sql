"""Central Prompt Catalog for NL2SQL Enterprise.
Consolidates all prompt templates and builders for SQL generation, validation, self-healing, and explanation.
"""
from app.prompts.sql_generation import SYSTEM_SQL_GENERATOR, build_sql_generation_prompt
from app.prompts.sql_critic import SYSTEM_SQL_CRITIC, build_sql_autofix_prompt
from app.prompts.explanation import SYSTEM_EXPLAINER, build_explanation_prompt
from app.prompts.suggestions import SYSTEM_SUGGESTIONS, build_suggestions_prompt

__all__ = [
    "SYSTEM_SQL_GENERATOR",
    "build_sql_generation_prompt",
    "SYSTEM_SQL_CRITIC",
    "build_sql_autofix_prompt",
    "SYSTEM_EXPLAINER",
    "build_explanation_prompt",
    "SYSTEM_SUGGESTIONS",
    "build_suggestions_prompt"
]
