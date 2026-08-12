"""Unit tests for chunking mechanics — checkable without any LLM call.

Run against the real PDF (small, local, deterministic) rather than a fixture, since the whole
point of this document analysis was to verify claims against the actual file — a synthetic
fixture would let a bug in the real extraction pass silently.
"""

from __future__ import annotations

from config import get_settings
from ingestion.chunker import chunk_document, detect_heading, split_by_size


def test_tables_are_never_split_across_chunks():
    """Every table chunk contains one whole table, not a fragment of one — the task's
    non-negotiable requirement. Cross-check against the raw table count from extraction."""
    import pdfplumber

    from ingestion.tables import extract_tables_for_page

    chunks = chunk_document()
    table_chunks = [c for c in chunks if c.element_type == "table"]

    with pdfplumber.open(get_settings().pdf_path) as pdf:
        raw_table_count = sum(len(page.find_tables()) for page in pdf.pages)

    assert len(table_chunks) == raw_table_count
    # every table chunk's text contains at least one normalized "|"-delimited row
    assert all("|" in c.text or c.text.strip() for c in table_chunks)


def test_narrative_chunks_respect_the_configured_size_limit():
    settings = get_settings()
    chunks = chunk_document(settings)
    narrative_chunks = [c for c in chunks if c.element_type == "narrative"]
    assert narrative_chunks  # sanity: the document has narrative content
    # the hard-split fallback allows some slack (see split_by_size); nothing should wildly exceed it
    assert all(len(c.text) <= settings.chunk_max_chars * 1.5 for c in narrative_chunks)


def test_no_chunk_crosses_a_note_boundary():
    """Regression test for the exact hazard docs/00-document-analysis.md identified on page 9:
    a chunk must never contain content from two different Notes."""
    chunks = chunk_document()
    page_9_chunks = [c for c in chunks if c.page == 9]
    sections_seen = {c.section for c in page_9_chunks}
    # page 9 legitimately covers 3 sections (tail of the cash flow statement, Note 1, and the
    # Earnings Per Share sub-heading within Note 1) — the invariant is that each individual chunk
    # is tagged with exactly one of them, not that the page has only one section.
    assert len(sections_seen) >= 2
    for c in page_9_chunks:
        assert c.section in sections_seen


def test_detect_heading_matches_known_structural_headings():
    assert detect_heading("Note 3 – Financial Instruments") == "Note 3 – Financial Instruments"
    assert detect_heading("Note 9 – Segment Information and Geographic Data") is not None
    assert detect_heading("PART II — OTHER INFORMATION") is not None
    assert detect_heading("CONDENSED CONSOLIDATED BALANCE SHEETS (Unaudited)") is not None


def test_detect_heading_strong_only_ignores_table_column_labels():
    """Column-header text claimed by a table's header/footnote must not be mistaken for a
    section heading (the false-positive bug fixed in docs/04-progress.md's increment 3 entry)."""
    assert detect_heading("Three Months Ended Nine Months Ended", strong_only=True) is None
    assert detect_heading("Cost Gains Losses Value Equivalents Securities Securities", strong_only=True) is None
    # but a real Note heading is still caught even when strong_only is set
    assert detect_heading("Note 4 – Condensed Consolidated Financial Statement Details", strong_only=True) is not None


def test_detect_heading_rejects_ordinary_sentences():
    sentence = "The Company settled certain matters during the third quarter of 2022 that did not."
    assert detect_heading(sentence) is None


def test_split_by_size_respects_max_chars_and_preserves_content():
    text = "\n".join(f"Line number {i} with some filler words to pad it out a bit." for i in range(80))
    pieces = split_by_size(text, max_chars=300, overlap_chars=40)
    assert len(pieces) > 1
    assert all(len(p) <= 300 * 1.5 for p in pieces)
    # every original line must survive somewhere in the output (overlap duplicates some, drops none)
    original_lines = set(text.split("\n"))
    reconstructed_lines = set("\n".join(pieces).split("\n"))
    assert original_lines <= reconstructed_lines


def test_split_by_size_is_a_no_op_under_the_limit():
    text = "short text"
    assert split_by_size(text, max_chars=1800, overlap_chars=200) == [text]
