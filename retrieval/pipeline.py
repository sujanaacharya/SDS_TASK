"""Fused retrieval: dense (Gemini + Chroma) and lexical (BM25) search combined via RRF.

See docs/01-architecture.md "7. Retrieval". Each side is searched out to
`retrieval_candidate_pool_k` candidates before fusion narrows down to the final `top_k` — fusing
from a wider pool gives a signal that's weak in one ranking but strong in the other a chance to
still surface after combination.
"""

from __future__ import annotations

from config import Settings, get_settings
from ingestion.models import Chunk, load_chunks
from retrieval.dense import dense_search
from retrieval.fusion import reciprocal_rank_fusion
from retrieval.lexical import LexicalIndex


def retrieve(query: str, settings: Settings | None = None, top_k: int | None = None) -> list[Chunk]:
    settings = settings or get_settings()
    k = top_k or settings.retrieval_top_k
    pool_k = max(settings.retrieval_candidate_pool_k, k)

    all_chunks = load_chunks(settings.chunks_path)
    lexical_index = LexicalIndex(all_chunks)

    dense_ranked = dense_search(query, top_k=pool_k, settings=settings)
    lexical_ranked = lexical_index.search(query, top_k=pool_k)

    return reciprocal_rank_fusion([dense_ranked, lexical_ranked], k=settings.rrf_k, top_k=k)
