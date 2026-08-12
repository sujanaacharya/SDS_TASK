"""Unit tests for lexical search and RRF fusion — checkable without any embedding or LLM call,
per the task's explicit call-out that retrieval fusion logic should be tested this way.
"""

from __future__ import annotations

from ingestion.models import Chunk
from retrieval.fusion import reciprocal_rank_fusion
from retrieval.lexical import LexicalIndex


def _chunk(id_: str, text: str) -> Chunk:
    return Chunk(id=id_, page=1, section="Test Section", element_type="narrative", text=text)


# --- LexicalIndex --------------------------------------------------------------------------


def test_lexical_search_finds_exact_dollar_figure():
    chunks = [
        _chunk("a", "Total net sales were $82,959 million for the quarter."),
        _chunk("b", "Research and development expenses increased significantly."),
        _chunk("c", "Total net sales were $63,948 million in the prior year."),
    ]
    index = LexicalIndex(chunks)
    results = index.search("82,959", top_k=3)
    assert results
    assert results[0].id == "a"


def test_lexical_search_finds_proper_noun():
    # BM25's IDF is `log((N - n + 0.5) / (n + 0.5))`, which is exactly 0 for a term appearing in
    # precisely half a 2-document corpus — a real mathematical property of BM25, not specific to
    # this implementation, but it means a 2-document corpus is a degenerate test case. A few
    # filler documents keep the corpus size realistic enough that "Epic"/"Games"/"lawsuit" (rare:
    # 1 of 5 docs) get a strongly positive IDF, the way they would in the real ~155-chunk index.
    chunks = [
        _chunk("a", "Epic Games filed a lawsuit against the Company."),
        _chunk("b", "The Company issues unsecured short-term promissory notes."),
        _chunk("c", "Research and development expenses increased during the quarter."),
        _chunk("d", "The Company repurchased shares under its buyback program."),
        _chunk("e", "Total net sales increased compared to the prior year."),
    ]
    index = LexicalIndex(chunks)
    results = index.search("Epic Games lawsuit", top_k=2)
    assert results
    assert results[0].id == "a"


def test_lexical_search_respects_top_k():
    chunks = [_chunk(str(i), f"quarter fiscal apple {i}") for i in range(10)]
    index = LexicalIndex(chunks)
    results = index.search("quarter fiscal", top_k=3)
    assert len(results) <= 3


def test_lexical_search_empty_index():
    index = LexicalIndex([])
    assert index.search("anything", top_k=5) == []


# --- reciprocal_rank_fusion ------------------------------------------------------------------


def test_rrf_combines_two_ranked_lists_by_reciprocal_rank():
    a, b, c, d = (_chunk(x, x) for x in "abcd")
    dense_ranked = [a, b, c]  # a=rank1, b=rank2, c=rank3
    lexical_ranked = [c, a, d]  # c=rank1, a=rank2, d=rank3

    fused = reciprocal_rank_fusion([dense_ranked, lexical_ranked], k=60, top_k=4)

    # a: 1/61 + 1/62 = 0.032522 (rank1 in dense, rank2 in lexical)
    # c: 1/63 + 1/61 = 0.032266 (rank3 in dense, rank1 in lexical)
    # b: 1/62         = 0.016129 (dense only)
    # d: 1/63         = 0.015873 (lexical only)
    assert [chunk.id for chunk in fused] == ["a", "c", "b", "d"]


def test_rrf_truncates_to_top_k():
    a, b, c = (_chunk(x, x) for x in "abc")
    fused = reciprocal_rank_fusion([[a, b, c]], k=60, top_k=2)
    assert len(fused) == 2
    assert [chunk.id for chunk in fused] == ["a", "b"]


def test_rrf_single_list_preserves_order():
    a, b, c = (_chunk(x, x) for x in "abc")
    fused = reciprocal_rank_fusion([[a, b, c]], k=60, top_k=3)
    assert [chunk.id for chunk in fused] == ["a", "b", "c"]


def test_rrf_handles_empty_lists():
    assert reciprocal_rank_fusion([], k=60, top_k=5) == []
    assert reciprocal_rank_fusion([[], []], k=60, top_k=5) == []


def test_rrf_a_chunk_ranked_high_in_both_lists_wins():
    a, b, c = (_chunk(x, x) for x in "abc")
    # 'a' is rank1 in both lists; should clearly outrank chunks appearing in only one list
    fused = reciprocal_rank_fusion([[a, b], [a, c]], k=60, top_k=3)
    assert fused[0].id == "a"
