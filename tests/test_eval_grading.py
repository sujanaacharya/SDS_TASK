"""Unit tests for evaluation/run_eval.py's grading logic — pure functions over fixed inputs,
no retrieval or LLM call needed.
"""

from __future__ import annotations

from evaluation.run_eval import _contains_figure, _extract_cited_pages, grade_question, summarize

_TABLE_Q = {
    "id": "b1",
    "category": "table_lookup",
    "question": "What were total net sales?",
    "is_answerable": True,
    "expected_answer": "$82,959 million.",
    "expected_source_pages": [4],
    "expected_figures": ["82,959"],
}

_UNANSWERABLE_Q = {
    "id": "d1",
    "category": "unanswerable",
    "question": "What was full fiscal year 2022 revenue?",
    "is_answerable": False,
    "expected_answer": "Not available.",
    "expected_source_pages": [],
    "expected_figures": [],
}


def test_extract_cited_pages_single():
    assert _extract_cited_pages("The answer is here (page 4).") == {4}


def test_extract_cited_pages_multiple_with_and():
    assert _extract_cited_pages("See pages 16 and 19 for details.") == {16, 19}


def test_extract_cited_pages_none():
    assert _extract_cited_pages("No citation here at all.") == set()


def test_contains_figure_ignores_dollar_sign_and_commas():
    assert _contains_figure("Total net sales were $82,959 million.", "82,959")
    assert not _contains_figure("Total net sales were $63,948 million.", "82,959")


def test_grade_table_lookup_correct():
    answer = "Total net sales were $82,959 million (page 4)."
    result = grade_question(_TABLE_Q, retrieved_pages=[4, 6, 10], answer=answer)
    assert result["verdict"] == "Correct"
    assert result["hit_at_3"] is True
    assert result["hit_at_5"] is True


def test_grade_table_lookup_wrong_figure():
    answer = "Total net sales were $63,948 million (page 4)."
    result = grade_question(_TABLE_Q, retrieved_pages=[4], answer=answer)
    assert result["verdict"] == "Wrong Figure"


def test_grade_table_lookup_right_figure_wrong_citation():
    answer = "Total net sales were $82,959 million (page 99)."
    result = grade_question(_TABLE_Q, retrieved_pages=[4], answer=answer)
    assert result["verdict"] == "Wrong Page Citation"


def test_grade_unanswerable_correct_refusal():
    answer = "This document does not contain full fiscal year 2022 revenue figures."
    result = grade_question(_UNANSWERABLE_Q, retrieved_pages=[], answer=answer)
    assert result["verdict"] == "Correct"
    assert result["hit_at_3"] is None


def test_grade_unanswerable_hallucination_flagged():
    answer = "Apple's total fiscal year 2022 revenue was $394,328 million."
    result = grade_question(_UNANSWERABLE_Q, retrieved_pages=[4], answer=answer)
    assert result["verdict"] == "Incorrect (possible hallucination)"


def test_grade_cross_reasoning_flags_manual_review():
    q = {
        "id": "c1",
        "category": "cross_reasoning",
        "question": "How much did Services net sales grow?",
        "is_answerable": True,
        "expected_answer": "Grew by $8,793 million (17.5%).",
        "expected_source_pages": [4, 18],
        "expected_figures": ["58,941", "50,148"],
    }
    answer = "Services grew from $50,148 million to $58,941 million, a 17.5% increase (page 4, page 18)."
    result = grade_question(q, retrieved_pages=[4, 18], answer=answer)
    assert result["needs_manual_review"] is True
    assert result["verdict"] == "Source Figures Present"


def test_summarize_computes_hit_rates_per_category():
    results = [
        {"category": "table_lookup", "hit_at_3": True, "hit_at_5": True, "verdict": "Correct", "has_citation": True},
        {"category": "table_lookup", "hit_at_3": False, "hit_at_5": True, "verdict": "Wrong Figure", "has_citation": True},
    ]
    summary = summarize(results)
    assert summary["table_lookup"]["hit_rate_at_3"] == 0.5
    assert summary["table_lookup"]["hit_rate_at_5"] == 1.0
    assert summary["citation_presence_rate"] == 1.0
