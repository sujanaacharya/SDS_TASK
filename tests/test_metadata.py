"""Unit tests for metadata attachment (page, section, element_type, fiscal_period).

fiscal_period cases use header text captured directly from the real PDF (see
docs/00-document-analysis.md and docs/04-progress.md's increment 4 entry for how each shape was
found), not synthetic examples, so a regression in the real extraction would be caught here.
"""

from __future__ import annotations

from config import get_settings
from ingestion.chunker import chunk_document
from ingestion.fiscal_period import parse_fiscal_period


def test_every_chunk_has_required_metadata():
    chunks = chunk_document()
    assert chunks
    for c in chunks:
        assert 1 <= c.page <= 28
        assert c.section and isinstance(c.section, str)
        assert c.element_type in ("narrative", "table")
        assert c.text.strip()
        assert c.id


def test_chunk_ids_are_unique():
    chunks = chunk_document()
    ids = [c.id for c in chunks]
    assert len(ids) == len(set(ids))


def test_narrative_chunks_always_have_null_fiscal_period():
    """Documented design decision (docs/01-architecture.md): only table chunks get a parsed
    fiscal_period; narrative chunks always get None."""
    chunks = chunk_document()
    assert all(c.fiscal_period is None for c in chunks if c.element_type == "narrative")


def test_table_chunk_fiscal_period_coverage():
    """31 tables total (docs/00-document-analysis.md); exactly one — the page 23 share-repurchase
    table — genuinely has no date-based column header and must honestly return None rather than
    a guess (verified: its period breakdown is in row labels, not the header)."""
    chunks = chunk_document()
    table_chunks = [c for c in chunks if c.element_type == "table"]
    assert len(table_chunks) == 31
    none_chunks = [c for c in table_chunks if c.fiscal_period is None]
    assert [c.page for c in none_chunks] == [23]


# --- fiscal_period parser: real header strings captured from the document ---------------------


def test_period_comparison_header_four_columns():
    header = (
        "CONDENSED CONSOLIDATED STATEMENTS OF OPERATIONS (Unaudited)\n"
        "(In millions, except number of shares which are reflected in thousands and per share amounts)\n"
        "Three Months Ended Nine Months Ended\n"
        "June 25, June 26, June 25, June 26,\n"
        "2022 2021 2022 2021"
    )
    result = parse_fiscal_period(header)
    assert result == (
        "Q3 FY2022 (June 25, 2022); Q3 FY2021 (June 26, 2021); "
        "9M FY2022 (June 25, 2022); 9M FY2021 (June 26, 2021)"
    )


def test_period_comparison_header_with_change_column():
    """MD&A tables (page 18/19) insert a "Change" column between the two years — the year line
    reads "2022 2021 Change 2022 2021 Change", not just years."""
    header = (
        "The following table shows net sales by category...\n"
        "Three Months Ended Nine Months Ended\n"
        "June 25, June 26, June 25, June 26,\n"
        "2022 2021 Change 2022 2021 Change"
    )
    result = parse_fiscal_period(header)
    assert result == (
        "Q3 FY2022 (June 25, 2022); Q3 FY2021 (June 26, 2021); "
        "9M FY2022 (June 25, 2022); 9M FY2021 (June 26, 2021)"
    )


def test_nine_months_only_header():
    header = "CONDENSED CONSOLIDATED STATEMENTS OF CASH FLOWS (Unaudited)\n(In millions)\nNine Months Ended\nJune 25, June 26,\n2022 2021"
    assert parse_fiscal_period(header) == "9M FY2022 (June 25, 2022); 9M FY2021 (June 26, 2021)"


def test_point_in_time_header():
    header = (
        "CONDENSED CONSOLIDATED BALANCE SHEETS (Unaudited)\n"
        "(In millions, except number of shares which are reflected in thousands and par value)\n"
        "June 25, September 25,\n"
        "2022 2021"
    )
    assert parse_fiscal_period(header) == "as of June 25, 2022; as of September 25, 2021"


def test_single_inline_date_header_note3():
    """Note 3's two fair-value tables (page 11) each cover one specific date, captured as a bare
    standalone line rather than a paired date/year line."""
    header_2022 = "September 25, 2021 (in millions):\nJune 25, 2022\nCash and Current Non-Current"
    header_2021 = "September 25, 2021\nCash and Current Non-Current"
    assert parse_fiscal_period(header_2022) == "as of June 25, 2022"
    assert parse_fiscal_period(header_2021) == "as of September 25, 2021"


def test_months_ended_prose_header_rsu_table():
    """The RSU rollforward table (page 15) states its single period in prose, and its captured
    header also contains an unrelated leaked date from its first data row ("Balance as of
    September 25, 2021") — the "months ended" phrase must win over that leaked date."""
    header = (
        "Restricted Stock Units\n"
        "A summary of the Company's restricted stock unit (“RSU”) activity and related "
        "information for the nine months ended June 25, 2022 is as follows:\n"
        "Number of Weighted-Average Aggregate\n"
        "RSUs Grant Date Fair Fair Value\n"
        "(in thousands) Value Per RSU (in millions)\n"
        "Balance as of September 25, 2021 240,427 $ 75.16"
    )
    assert parse_fiscal_period(header) == "9M FY2022 (June 25, 2022)"


def test_monthly_bucket_header_returns_none():
    """The share repurchase table (page 23) has no date-based column header at all — its period
    breakdown is in row labels ("March 27, 2022 to April 30, 2022:")."""
    header = (
        "Total Number of Approximate Dollar\n"
        "Shares Value of\n"
        "Purchased as Part Shares That May Yet Be\n"
        "Total Number Average Price of Publicly Purchased\n"
        "of Shares Paid Per Announced Plans or Under the Plans or\n"
        "Periods Purchased Share Programs Programs (1)"
    )
    assert parse_fiscal_period(header) is None


def test_empty_header_returns_none():
    assert parse_fiscal_period("") is None
    assert parse_fiscal_period(None) is None
