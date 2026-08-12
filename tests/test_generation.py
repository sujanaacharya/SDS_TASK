"""Unit tests for prompt construction — checkable without any LLM call."""

from __future__ import annotations

from generation.answer import build_prompt
from ingestion.models import Chunk


def _chunk(**overrides) -> Chunk:
    defaults = dict(
        id="p04-t003",
        page=4,
        section="CONDENSED CONSOLIDATED STATEMENTS OF OPERATIONS (Unaudited)",
        element_type="table",
        text="Total net sales | 82,959 | 81,434 | 304,182 | 282,457",
        fiscal_period="Q3 FY2022 (June 25, 2022); Q3 FY2021 (June 26, 2021)",
    )
    defaults.update(overrides)
    return Chunk(**defaults)


def test_prompt_includes_question_and_chunk_text():
    prompt = build_prompt("What were total net sales?", [_chunk()])
    assert "What were total net sales?" in prompt
    assert "82,959" in prompt


def test_prompt_tags_page_and_fiscal_period_for_each_chunk():
    prompt = build_prompt("q", [_chunk()])
    assert "page 4" in prompt
    assert "Q3 FY2022 (June 25, 2022)" in prompt


def test_prompt_instructs_citation_and_refusal_behavior():
    prompt = build_prompt("q", [_chunk()])
    assert "cite" in prompt.lower() or "page number" in prompt.lower()
    assert "does not contain" in prompt.lower() or "say so" in prompt.lower()


def test_prompt_handles_no_retrieved_chunks():
    prompt = build_prompt("What is Apple's headcount?", [])
    assert "no excerpts retrieved" in prompt.lower()
    assert "What is Apple's headcount?" in prompt


def test_prompt_omits_fiscal_period_tag_when_absent():
    narrative = _chunk(
        id="p23-n100",
        element_type="narrative",
        text="None.",
        fiscal_period=None,
    )
    prompt = build_prompt("q", [narrative])
    # "period:" (with colon) only appears as the per-chunk fiscal_period tag; the instructions
    # text mentions "fiscal period" without a colon, so this isolates the tag specifically.
    assert "period:" not in prompt
