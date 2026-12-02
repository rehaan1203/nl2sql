"""Stage 3: SchemaGraph DAG & Foreign Key Join Path Resolver.

In-memory graph of table relationships and foreign keys. Resolves multi-table
join paths using shortest-path traversal to eliminate join hallucinations.
"""
import logging
from typing import Dict, List, Set, Optional, Tuple
from collections import deque, defaultdict
from app.rag.models import JoinEdge, JoinPath

logger = logging.getLogger(__name__)


class SchemaGraphStore:
    """Directed graph representing tables, foreign keys, and shortest join path discovery."""

    def __init__(self):
        # table -> list of (neighbor_table, JoinEdge)
        self.adj: Dict[str, List[Tuple[str, JoinEdge]]] = defaultdict(list)
        self.tables: Set[str] = set()

    def add_table(self, table_name: str):
        """Register a table node in the graph."""
        self.tables.add(table_name)

    def add_relationship(
        self,
        from_table: str,
        from_col: str,
        to_table: str,
        to_col: str,
        join_type: str = "INNER JOIN"
    ):
        """Add bidirectional foreign key edge between two tables."""
        self.tables.add(from_table)
        self.tables.add(to_table)

        # Forward edge (child -> parent)
        edge_fwd = JoinEdge(
            source_table=from_table,
            target_table=to_table,
            source_column=from_col,
            target_column=to_col,
            join_type=join_type,
            join_clause=f"{from_table}.{from_col} = {to_table}.{to_col}"
        )
        self.adj[from_table].append((to_table, edge_fwd))

        # Reverse edge (parent -> child)
        edge_rev = JoinEdge(
            source_table=to_table,
            target_table=from_table,
            source_column=to_col,
            target_column=from_col,
            join_type=join_type,
            join_clause=f"{to_table}.{to_col} = {from_table}.{from_col}"
        )
        self.adj[to_table].append((from_table, edge_rev))

        logger.debug(f"🔗 SchemaGraph edge added: {from_table}.{from_col} <-> {to_table}.{to_col}")

    def find_shortest_join_path(self, start_table: str, end_table: str) -> Optional[JoinPath]:
        """
        Find shortest join path between two tables using BFS.
        Returns JoinPath with exact ordered tables, join edges, and SQL join clause.
        """
        if start_table == end_table:
            return JoinPath(
                tables=[start_table],
                edges=[],
                sql_join_clause=f"FROM {start_table}",
                hop_count=0
            )

        if start_table not in self.tables or end_table not in self.tables:
            return None

        # Queue contains: (current_table, [path_tables], [path_edges])
        queue = deque([(start_table, [start_table], [])])
        visited: Set[str] = {start_table}

        while queue:
            curr, path_tables, path_edges = queue.popleft()

            if curr == end_table:
                # Build SQL JOIN clause
                join_clauses = [f"FROM {path_tables[0]}"]
                for i, edge in enumerate(path_edges):
                    target = path_tables[i + 1]
                    join_clauses.append(f"{edge.join_type} {target} ON {edge.join_clause}")

                return JoinPath(
                    tables=path_tables,
                    edges=path_edges,
                    sql_join_clause=" ".join(join_clauses),
                    hop_count=len(path_edges)
                )

            for neighbor, edge in self.adj[curr]:
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append((neighbor, path_tables + [neighbor], path_edges + [edge]))

        return None

    def resolve_multi_table_joins(self, target_tables: List[str]) -> Optional[JoinPath]:
        """
        Resolve shortest spanning tree connecting multiple target tables.
        Automatically discovers required junction tables (e.g. users -> orders -> order_items -> products).
        """
        if not target_tables:
            return None

        clean_targets = [t for t in target_tables if t in self.tables]
        if not clean_targets:
            return None

        if len(clean_targets) == 1:
            return JoinPath(
                tables=[clean_targets[0]],
                edges=[],
                sql_join_clause=f"FROM {clean_targets[0]}",
                hop_count=0
            )

        # Incremental join path building from root
        root = clean_targets[0]
        connected_tables: List[str] = [root]
        all_edges: List[JoinEdge] = []
        remaining = set(clean_targets[1:])

        while remaining:
            best_path: Optional[JoinPath] = None
            best_target: Optional[str] = None

            for src in connected_tables:
                for tgt in remaining:
                    path = self.find_shortest_join_path(src, tgt)
                    if path and (best_path is None or path.hop_count < best_path.hop_count):
                        best_path = path
                        best_target = tgt

            if not best_path:
                logger.warning(f"⚠️ Unconnected schema graph island for tables: {remaining}")
                break

            # Add intermediate and target tables
            for t, edge in zip(best_path.tables[1:], best_path.edges):
                if t not in connected_tables:
                    connected_tables.append(t)
                    all_edges.append(edge)

            remaining.remove(best_target)

        # Assemble full SQL JOIN clause
        join_clauses = [f"FROM {connected_tables[0]}"]
        for edge in all_edges:
            join_clauses.append(f"{edge.join_type} {edge.target_table} ON {edge.join_clause}")

        return JoinPath(
            tables=connected_tables,
            edges=all_edges,
            sql_join_clause=" ".join(join_clauses),
            hop_count=len(all_edges)
        )
