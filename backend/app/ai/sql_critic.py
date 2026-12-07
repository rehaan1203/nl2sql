"""Two-Tier SQL Critic & Automated Self-Healing Error Repair Loop.

Tier 1: Static AST safety & syntax parsing via sqlparse.
Tier 2: Pre-flight dry-run execution with EXPLAIN QUERY PLAN on target DB.
Self-Healing: Automatic repair loop sending exact database errors back to the LLM (Mistral Codestral).
"""
import re
import os
import logging
import sqlite3
from typing import Dict, Any, Optional, Tuple, List
from pydantic import BaseModel, Field
import sqlparse

from app.config import settings
from app.ai.client import GenAIClient, get_genai_client
from app.prompts.sql_critic import SYSTEM_SQL_CRITIC, build_sql_autofix_prompt

logger = logging.getLogger(__name__)


class CriticResult(BaseModel):
    """Result returned by the SQL Critic."""
    valid: bool
    sql: str
    error: Optional[str] = None
    auto_fix_applied: bool = False
    attempts: int = 1
    reasoning: Optional[str] = None
    warnings: List[str] = Field(default_factory=list)


class SQLCritic:
    """Two-tier SQL Critic with EXPLAIN QUERY PLAN pre-validation and self-healing loop."""

    def __init__(self, client: Optional[GenAIClient] = None, max_retries: int = 3):
        self.client = client or get_genai_client()
        self.max_retries = max_retries

    def check_static_ast(self, sql: str, allow_writes: bool = False) -> Tuple[bool, Optional[str], List[str]]:
        """
        Tier 1: Static AST syntax & safety parsing.
        Returns: (is_valid, error_message_or_None, list_of_warnings).
        """
        if not sql or not sql.strip():
            return False, "SQL query cannot be empty", []

        cleaned = sql.strip().rstrip(';')
        parsed = [s for s in sqlparse.parse(cleaned) if str(s).strip()]
        if not parsed:
            return False, "Failed to parse SQL syntax", []
        if len(parsed) > 1:
            return False, "Unauthorized operation: multiple stacked SQL statements are forbidden.", []

        stmt = parsed[0]
        stmt_type = stmt.get_type()
        warnings: List[str] = []

        # Block dangerous SQLite/admin commands regardless of write mode
        first_token = str(stmt).strip().split()[0].upper() if str(stmt).strip() else ""
        if first_token in ("ATTACH", "DETACH", "PRAGMA", "VACUUM", "REINDEX") or stmt_type in ("ATTACH", "DETACH", "PRAGMA"):
            return False, f"Unauthorized operation: {first_token or stmt_type} is strictly forbidden.", []

        # Read-only enforcement when writes are not permitted
        if not allow_writes and stmt_type in ("DROP", "ALTER", "TRUNCATE", "DELETE", "UPDATE", "INSERT", "CREATE", "REPLACE"):
            return False, f"Unauthorized operation: {stmt_type} is strictly forbidden in read-only mode.", []

        # Enforce WHERE clause on UPDATE/DELETE to prevent catastrophic data wipes
        if stmt_type in ("UPDATE", "DELETE"):
            sql_upper = sql.upper()
            if not re.search(r'\bWHERE\b', sql_upper):
                return False, f"Hazardous operation: {stmt_type} must include a WHERE clause.", []

        return True, None, warnings

    def check_engine_explain_plan(
        self,
        sql: str,
        db_path_or_url: str
    ) -> Tuple[bool, Optional[str]]:
        """
        Tier 2: Pre-flight dry-run execution using EXPLAIN QUERY PLAN.
        Catches invalid table names, missing columns, and ambiguous join references.
        """
        if not db_path_or_url:
            return True, None

        # Clean SQLite path if uri format
        clean_path = db_path_or_url.replace("sqlite:///", "").replace("sqlite://", "")
        clean_path = clean_path.split("?")[0]

        # For SQLite databases
        if os.path.exists(clean_path):
            try:
                conn = sqlite3.connect(clean_path, timeout=settings.sql_execution_timeout)
                cursor = conn.cursor()
                # Run EXPLAIN QUERY PLAN (does NOT execute write operations)
                clean_sql = sql.strip().rstrip(';')
                cursor.execute(f"EXPLAIN QUERY PLAN {clean_sql}")
                cursor.fetchall()
                conn.close()
                return True, None
            except sqlite3.Error as e:
                return False, str(e)
            except Exception as e:
                return False, str(e)

        return True, None

    def validate_and_heal(
        self,
        natural_language: str,
        sql: str,
        schema_prompt_text: str,
        db_path_or_url: str = "",
        allow_writes: bool = False,
        dialect: str = "SQLite"
    ) -> CriticResult:
        """
        Validate candidate SQL and execute self-healing loop if errors are detected.
        Executes up to max_retries repair iterations.
        """
        current_sql = sql
        auto_fix_applied = False
        attempts = 0

        for attempt in range(1, self.max_retries + 1):
            attempts = attempt

            # Tier 1: Static AST validation
            ast_valid, ast_err, warnings = self.check_static_ast(current_sql, allow_writes=allow_writes)
            if not ast_valid:
                logger.warning(f"⚠️ SQL Critic Tier 1 failed (Attempt {attempt}): {ast_err}")
                if attempt == self.max_retries:
                    return CriticResult(
                        valid=False,
                        sql=current_sql,
                        error=ast_err,
                        auto_fix_applied=auto_fix_applied,
                        attempts=attempts,
                        warnings=warnings
                    )
                # Attempt self-heal
                current_sql = self._heal_query(natural_language, current_sql, ast_err or "", schema_prompt_text, dialect)
                auto_fix_applied = True
                continue

            # Tier 2: DB Engine EXPLAIN QUERY PLAN validation
            plan_valid, plan_err = self.check_engine_explain_plan(current_sql, db_path_or_url)
            if not plan_valid:
                logger.warning(f"⚠️ SQL Critic Tier 2 failed (Attempt {attempt}): {plan_err}")
                if attempt == self.max_retries:
                    return CriticResult(
                        valid=False,
                        sql=current_sql,
                        error=plan_err,
                        auto_fix_applied=auto_fix_applied,
                        attempts=attempts,
                        warnings=warnings
                    )
                # Attempt self-heal
                current_sql = self._heal_query(natural_language, current_sql, plan_err or "", schema_prompt_text, dialect)
                auto_fix_applied = True
                continue

            # Both tiers passed!
            logger.info(f"✅ SQL Critic passed on attempt {attempt}: '{current_sql[:50]}'")
            return CriticResult(
                valid=True,
                sql=current_sql,
                auto_fix_applied=auto_fix_applied,
                attempts=attempts,
                warnings=warnings,
                reasoning="Query successfully verified by AST safety and EXPLAIN QUERY PLAN."
            )

        return CriticResult(
            valid=False,
            sql=current_sql,
            error="Exceeded maximum self-healing attempts",
            auto_fix_applied=auto_fix_applied,
            attempts=attempts
        )

    def _heal_query(
        self,
        natural_language: str,
        failed_sql: str,
        error_msg: str,
        schema_prompt_text: str,
        dialect: str
    ) -> str:
        """Call specialist LLM (Mistral Codestral) with error diagnostic prompt to self-heal SQL."""
        autofix_prompt = build_sql_autofix_prompt(
            natural_language=natural_language,
            failed_sql=failed_sql,
            error_message=error_msg,
            schema_prompt_text=schema_prompt_text,
            dialect=dialect
        )
        logger.info(f"🩺 Self-Healing Loop triggered for error: '{error_msg}'")
        # Route to specialist tier (Mistral Codestral)
        repaired_sql = self.client.generate_sql(
            prompt=autofix_prompt,
            system_prompt=SYSTEM_SQL_CRITIC,
            model_tier="specialist"
        )
        return repaired_sql or failed_sql
