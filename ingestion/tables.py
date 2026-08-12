"""Table-aware post-processing: header/footnote capture and row normalization.

See docs/00-document-analysis.md ("Tables: inventory and shape") for why this cannot be a naive
`find_tables()`-bbox-only read: period headers sit above the table's bbox, footnotes sit below it,
and raw column index is not stable across rows (Apple only prints "$" on the first/last row of a
block, shifting every other row's raw cells left). See docs/01-architecture.md ("2. Table-aware
extraction") for the chosen approach this module implements.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from pdfplumber.page import Page

_FOOTNOTE_MARKER = re.compile(r"^\(\d+\)")
_HEADER_LOOKBACK_LINES = 6
_FOOTNOTE_MAX_LINES = 15

#: Page-footer boilerplate repeated on every content page (e.g. "Apple Inc. | Q3 2022 Form 10-Q |
#: 8") — must be filtered out of header/footnote capture, or it leaks into a table's footnote text
#: when the table is the last element on the page (observed on page 11's Note 3 table).
FOOTER_RE = re.compile(r"^Apple Inc\.\s*\|\s*Q3 2022 Form 10-Q\s*\|\s*\d+$")


@dataclass
class ExtractedTable:
    """A table with its surrounding context captured and its rows normalized."""

    page_number: int
    bbox: tuple[float, float, float, float]
    header_text: str
    rows: list[list[str]]
    footnote_text: str

    def to_text(self) -> str:
        """Serialize to a compact text block — what actually goes into embedding/LLM context."""
        parts: list[str] = []
        if self.header_text:
            parts.append(self.header_text)
        parts.extend(" | ".join(row) for row in self.rows)
        if self.footnote_text:
            parts.append(self.footnote_text)
        return "\n".join(parts)


def normalize_row(row: list[str | None]) -> list[str]:
    """Drop layout-artifact cells, preserving left-to-right order within the row.

    Only `None`, empty, and bare `"$"` cells are dropped. `"—"` (em dash, an explicit
    zero/not-applicable value in this filing) is real data and is kept. Normalization is done
    per-row, independently, because raw column index is not semantically stable across rows in
    this document (verified in docs/00-document-analysis.md) — dropping whole columns would
    misalign values on rows that don't share the same `$`-glyph pattern as their neighbors.
    """
    return [cell.strip() for cell in row if cell is not None and cell.strip() not in ("", "$")]


def _capture_header(page: Page, top_boundary: float, table_top: float) -> str:
    """Grab the trailing lines of text between `top_boundary` and the table's top edge."""
    if table_top <= top_boundary:
        return ""
    region = page.crop((0, top_boundary, page.width, table_top))
    lines = [
        line
        for line in (region.extract_text() or "").split("\n")
        if line.strip() and not FOOTER_RE.match(line.strip())
    ]
    return "\n".join(lines[-_HEADER_LOOKBACK_LINES:])


def _capture_footnote(page: Page, table_bottom: float, bottom_boundary: float) -> str:
    """Grab footnote-marker text between the table's bottom edge and `bottom_boundary`.

    Only captured if the first line in that region actually starts with a footnote marker like
    "(1)" — otherwise the region is the start of unrelated narrative (e.g. a new sub-heading), not
    a footnote, and nothing is captured.
    """
    if bottom_boundary <= table_bottom:
        return ""
    region = page.crop((0, table_bottom, page.width, bottom_boundary))
    lines = [
        line
        for line in (region.extract_text() or "").split("\n")
        if line.strip() and not FOOTER_RE.match(line.strip())
    ]
    if not lines or not _FOOTNOTE_MARKER.match(lines[0]):
        return ""
    return "\n".join(lines[:_FOOTNOTE_MAX_LINES])


def extract_tables_for_page(page: Page, page_number: int) -> list[ExtractedTable]:
    """Detect tables on `page`, capturing header/footnote context and normalizing rows.

    Multiple tables can share a page (e.g. Note 3's June-2022 and September-2021 tables both sit
    on page 11); header/footnote capture is bounded by neighboring tables so context is never
    attributed to the wrong table.
    """
    raw_tables = page.find_tables()
    results: list[ExtractedTable] = []
    for i, table in enumerate(raw_tables):
        _, top, _, bottom = table.bbox
        prev_bottom = raw_tables[i - 1].bbox[3] if i > 0 else 0.0
        next_top = raw_tables[i + 1].bbox[1] if i + 1 < len(raw_tables) else page.height

        header_text = _capture_header(page, prev_bottom, top)
        footnote_text = _capture_footnote(page, bottom, next_top)
        normalized_rows = [normalize_row(row) for row in table.extract()]
        normalized_rows = [row for row in normalized_rows if row]

        results.append(
            ExtractedTable(
                page_number=page_number,
                bbox=tuple(round(v, 2) for v in table.bbox),
                header_text=header_text,
                rows=normalized_rows,
                footnote_text=footnote_text,
            )
        )
    return results


if __name__ == "__main__":
    import pdfplumber

    from config import get_settings

    settings = get_settings()
    with pdfplumber.open(settings.pdf_path) as pdf:
        for page_number in (4, 11):
            page = pdf.pages[page_number - 1]
            tables = extract_tables_for_page(page, page_number)
            print(f"=== Page {page_number}: {len(tables)} table(s) ===")
            for t in tables:
                print(t.to_text())
                print("---")
