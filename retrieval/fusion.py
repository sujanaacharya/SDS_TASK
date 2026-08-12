"""Reciprocal Rank Fusion — combines the dense and lexical ranked lists with no score
normalization step. See docs/01-architecture.md "7. Retrieval" for why RRF over a weighted score
sum: dense cosine similarity and BM25 scores aren't on the same scale, so combining by rank rather
than raw score avoids having to invent a normalization scheme with no labeled data to tune it.
"""

from __future__ import annotations

from ingestion.models import Chunk


def reciprocal_rank_fusion(ranked_lists: list[list[Chunk]], k: int, top_k: int) -> list[Chunk]:
    """Fuse multiple ranked chunk lists: score(chunk) = sum(1 / (k + rank)) across every list it
    appears in, rank being its 1-indexed position within that list. Ties are broken by chunk id
    for a deterministic order. `k` is the standard RRF constant (dampens the impact of a rank-1
    position so one list can't dominate the fused order by itself)."""
    scores: dict[str, float] = {}
    chunk_by_id: dict[str, Chunk] = {}
    for ranked in ranked_lists:
        for rank, chunk in enumerate(ranked, start=1):
            scores[chunk.id] = scores.get(chunk.id, 0.0) + 1.0 / (k + rank)
            chunk_by_id[chunk.id] = chunk

    ordered_ids = sorted(scores, key=lambda cid: (-scores[cid], cid))
    return [chunk_by_id[cid] for cid in ordered_ids[:top_k]]
