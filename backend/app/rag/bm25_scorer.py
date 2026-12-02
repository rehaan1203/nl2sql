"""Stage 2: BM25 Sparse Scorer for NL2SQL Schema Retrieval.

Provides exact token and acronym matching (e.g. 'cust_id', 'mrr_cents', 'user_email')
so technical database identifiers are never lost or diluted by dense vector embeddings.
"""
import math
import re
from typing import List, Dict, Tuple, Optional
from collections import Counter
from app.rag.models import SchemaChunk

logger = logging = __import__('logging').getLogger(__name__)


class BM25Index:
    """In-memory Okapi BM25 sparse lexical retrieval engine for database schemas."""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.doc_len: Dict[str, int] = {}
        self.avg_doc_len: float = 0.0
        self.doc_count: int = 0
        self.corpus: Dict[str, SchemaChunk] = {}
        self.doc_freqs: Dict[str, int] = Counter()
        self.term_freqs: Dict[str, Counter] = {}

    def tokenize(self, text: str) -> List[str]:
        """
        Tokenize text preserving database identifiers, snake_case, table.column dots, and numbers.
        Example: 'users.user_id' -> ['users.user_id', 'users', 'user_id', 'user', 'id']
        """
        if not text:
            return []

        cleaned = text.lower()
        # 1. Base tokens with dot and underscore
        base_tokens = re.findall(r'[a-z0-9_.]+', cleaned)

        # 2. Decompose compound identifiers for granular recall
        expanded_tokens: List[str] = []
        for t in base_tokens:
            expanded_tokens.append(t)
            if '.' in t:
                parts = t.split('.')
                expanded_tokens.extend(p for p in parts if p)
            if '_' in t:
                parts = t.split('_')
                expanded_tokens.extend(p for p in parts if p)

        return expanded_tokens

    def index_chunks(self, chunks: List[SchemaChunk]):
        """Index a collection of SchemaChunk items."""
        self.doc_len.clear()
        self.corpus.clear()
        self.doc_freqs.clear()
        self.term_freqs.clear()

        total_length = 0
        self.doc_count = len(chunks)

        for chunk in chunks:
            self.corpus[chunk.id] = chunk
            # Tokenize content + table name + column name + sample values
            full_text = f"{chunk.table_name} {chunk.column_name or ''} {chunk.content} {' '.join(chunk.sample_values)}"
            tokens = self.tokenize(full_text)
            length = len(tokens)
            self.doc_len[chunk.id] = length
            total_length += length

            tf = Counter(tokens)
            self.term_freqs[chunk.id] = tf

            for term in tf.keys():
                self.doc_freqs[term] += 1

        self.avg_doc_len = (total_length / self.doc_count) if self.doc_count > 0 else 0.0
        logger.debug(f"📚 BM25 index populated with {self.doc_count} schema chunks")

    def _idf(self, term: str) -> float:
        """Calculate Robertson-Spärck Jones IDF with floor protection."""
        n_q = self.doc_freqs.get(term, 0)
        if n_q == 0:
            return 0.0
        return math.log(1.0 + (self.doc_count - n_q + 0.5) / (n_q + 0.5))

    def search(self, query: str, top_k: int = 10) -> List[Tuple[SchemaChunk, float]]:
        """
        Execute BM25 Okapi search against schema corpus.
        Returns sorted list of (SchemaChunk, bm25_score).
        """
        if not self.corpus or not query:
            return []

        tokens = self.tokenize(query)
        if not tokens:
            return []

        scores: Dict[str, float] = Counter()

        for term in tokens:
            idf = self._idf(term)
            if idf <= 0.0:
                continue

            for doc_id, tf_counter in self.term_freqs.items():
                f_q = tf_counter.get(term, 0)
                if f_q == 0:
                    continue

                d_len = self.doc_len.get(doc_id, self.avg_doc_len)
                denom = f_q + self.k1 * (1.0 - self.b + self.b * (d_len / (self.avg_doc_len or 1.0)))
                score_contrib = idf * (f_q * (self.k1 + 1.0)) / denom
                scores[doc_id] += score_contrib

        ranked = scores.most_common(top_k)
        return [(self.corpus[doc_id], round(score, 4)) for doc_id, score in ranked if score > 0.0]
