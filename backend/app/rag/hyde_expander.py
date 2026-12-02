"""Stage 1: Hypothetical SQL & Schema Expander (HySE) for NL2SQL CRAG.

Bridges the vocabulary gap between business language and physical database columns/tables.
Operates with instant 0ms deterministic rule expansion, with optional fast LLM synthesis.
"""
import re
import logging
from typing import List, Dict, Set, Optional

logger = logging.getLogger(__name__)

# Common business vocabulary to canonical SQL concept mappings
DOMAIN_SYNONYMS: Dict[str, List[str]] = {
    "revenue": ["amount", "total", "price", "subtotal", "cost", "sum", "sales", "cents"],
    "sales": ["revenue", "amount", "total", "orders", "invoices", "transactions"],
    "spend": ["amount", "total", "cost", "price", "sum", "expenses"],
    "customer": ["users", "clients", "accounts", "buyers", "members", "customer_id", "user_id"],
    "user": ["customers", "accounts", "members", "profiles", "user_id", "id"],
    "client": ["customers", "users", "accounts", "client_id"],
    "buyer": ["customers", "users", "purchasers"],
    "product": ["items", "inventory", "catalog", "goods", "product_id", "sku"],
    "item": ["products", "order_items", "line_items", "goods", "item_id"],
    "order": ["purchases", "sales", "transactions", "invoices", "orders", "order_id"],
    "purchase": ["orders", "transactions", "order_items", "sales"],
    "location": ["city", "state", "country", "region", "address", "zip", "postal_code"],
    "state": ["region", "province", "location", "address"],
    "status": ["state", "condition", "is_active", "stage"],
    "date": ["created_at", "updated_at", "timestamp", "order_date", "day", "month", "year"],
    "recent": ["created_at", "updated_at", "latest", "newest", "max"],
    "count": ["total", "number", "quantity", "sum", "frequency", "row_count"],
    "expensive": ["price", "cost", "high", "max", "top"],
    "cheapest": ["price", "cost", "low", "min", "bottom"],
}


class HySEExpander:
    """Hypothetical SQL & Schema Expander (Stage 1)."""

    def __init__(self, llm=None):
        self.llm = llm

    def expand_query(self, natural_language: str) -> str:
        """
        Expand natural language query with relevant database synonyms and structural tokens.
        Preserves original query and appends high-probability SQL column/table tokens.
        """
        if not natural_language or not natural_language.strip():
            return natural_language

        tokens = re.findall(r'[a-z0-9_]+', natural_language.lower())
        expansion_terms: Set[str] = set()

        for token in tokens:
            # Check domain synonyms
            if token in DOMAIN_SYNONYMS:
                expansion_terms.update(DOMAIN_SYNONYMS[token])

            # Stem check (e.g. 'customers' -> 'customer')
            if token.endswith('s') and token[:-1] in DOMAIN_SYNONYMS:
                expansion_terms.update(DOMAIN_SYNONYMS[token[:-1]])
            if token.endswith('ies') and (token[:-3] + 'y') in DOMAIN_SYNONYMS:
                expansion_terms.update(DOMAIN_SYNONYMS[token[:-3] + 'y'])

        if expansion_terms:
            expanded_text = f"{natural_language} {' '.join(sorted(expansion_terms))}"
            logger.debug(f"🔍 HySE expanded '{natural_language[:40]}' with {len(expansion_terms)} terms")
            return expanded_text

        return natural_language

    def generate_hypothetical_sql(self, natural_language: str, available_tables: Optional[List[str]] = None) -> str:
        """
        Generate a hypothetical SQL skeleton to guide dense and sparse retrieval.
        Deterministic template fallback executes in 0 ms.
        """
        nl_lower = natural_language.lower()
        selected_table = "main_table"

        if available_tables:
            for t in available_tables:
                if t.lower() in nl_lower or t.lower()[:-1] in nl_lower:
                    selected_table = t
                    break

        # Check intent
        if any(w in nl_lower for w in ["how many", "count", "number of", "total count"]):
            return f"SELECT COUNT(*) FROM {selected_table};"
        elif any(w in nl_lower for w in ["sum", "total revenue", "total sales", "total amount"]):
            return f"SELECT SUM(amount) FROM {selected_table};"
        elif any(w in nl_lower for w in ["average", "avg", "mean"]):
            return f"SELECT AVG(amount) FROM {selected_table};"
        elif any(w in nl_lower for w in ["top", "highest", "most", "best"]):
            return f"SELECT * FROM {selected_table} ORDER BY amount DESC LIMIT 10;"
        else:
            return f"SELECT * FROM {selected_table} LIMIT 20;"
