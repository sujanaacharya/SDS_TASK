"""BM25 lexical search over chunk text — the exact-token half of hybrid retrieval.

See docs/01-architecture.md "7. Retrieval": dense embeddings compress exact numbers and rare
tokens poorly, so specific dollar figures, proper nouns, and literal strings like "10-Q" need a
lexical signal alongside the dense one. Rebuilt from `chunks.jsonl` on demand rather than
persisted — the document is small (~155 chunks), so a fresh BM25Okapi build is milliseconds and
avoids any pickle version-compatibility concerns.
"""

from __future__ import annotations

import re

from rank_bm25 import BM25Okapi

from ingestion.models import Chunk

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


class LexicalIndex:
    """A BM25 index over a fixed list of chunks, built once and queried repeatedly."""

    def __init__(self, chunks: list[Chunk]) -> None:
        self.chunks = chunks
        # BM25Okapi divides by corpus size internally and errors on an empty corpus.
        self._bm25 = BM25Okapi([_tokenize(c.text) for c in chunks]) if chunks else None

    def search(self, query: str, top_k: int) -> list[Chunk]:
        if self._bm25 is None:
            return []
        scores = self._bm25.get_scores(_tokenize(query))
        ranked = sorted(zip(self.chunks, scores), key=lambda pair: pair[1], reverse=True)
        return [chunk for chunk, score in ranked[:top_k] if score > 0]
