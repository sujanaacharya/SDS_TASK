"""Section-aware chunking: turns per-page tables + narrative text into a flat list of Chunks.

Design (see docs/01-architecture.md "3. Chunking strategy"):
  - Table chunks: one table = one chunk, always (tables.py already captured header/footnote
    context and normalized rows).
  - Narrative chunks: the text *outside* every table's bbox on a page, scanned line by line for
    section headings (Part/Item/Note/statement titles, plus a generic short-line heuristic for
    finer subsections like "iPhone" or "Gross Margin"). A heading starts a new section and flushes
    the previous buffer. Buffers exceeding `chunk_max_chars` are split further on line boundaries
    with a small overlap, never mid-table (tables are never part of a narrative buffer).

`section` tracks the most specific heading seen so far in reading order, and carries across pages
(e.g. Note 3 spans pages 11-13 with the heading only stated once, on page 11).
"""

from __future__ import annotations

import re

import pdfplumber

from config import Settings, get_settings
from ingestion.fiscal_period import parse_fiscal_period
from ingestion.models import Chunk
from ingestion.tables import FOOTER_RE, ExtractedTable, extract_tables_for_page

_UNINFORMATIVE_HEADER_MAX_LINES = 3

_STRUCTURAL_HEADING_PATTERNS = [
    re.compile(r"^PART\s+[IVX]+\s*[—-]"),
    re.compile(r"^Item\s+\d+[A-Z]?\.\s+\S"),
    re.compile(r"^Note\s+\d+\s*[–-]\s*\S"),
    re.compile(r"^CONDENSED CONSOLIDATED\b"),
    re.compile(r"^TABLE OF CONTENTS$"),
    re.compile(r"^SIGNATURE$"),
    re.compile(r"^Exhibit\s+\d+\.\d+$"),
]


def detect_heading(line: str, strong_only: bool = False) -> str | None:
    """Return a normalized section name if `line` is a heading, else None.

    Strong structural patterns (Part/Item/Note/statement titles) are checked first and always
    apply. A generic fallback heuristic additionally catches shorter document subsections (e.g.
    "iPhone", "Gross Margin", "COVID-19") that render as their own standalone line in this
    document — verified in docs/00-document-analysis.md's page previews.

    `strong_only=True` disables the generic fallback. It must be used for lines already claimed
    as a neighboring table's header/footnote text (see `_gap_claim_counts`): those lines are
    table column labels ("Three Months Ended Nine Months Ended", "Cost Gains Losses Value...")
    that are short, capitalized, and punctuation-free — exactly what the generic heuristic looks
    for — but are not section headings. Real section-declaring headings (Note/Item/Part/statement
    titles) always match a strong structural pattern regardless of this flag, so nothing is lost
    by restricting the generic fallback to genuine narrative text.
    """
    stripped = line.strip()
    if not stripped or FOOTER_RE.match(stripped):
        return None

    for pattern in _STRUCTURAL_HEADING_PATTERNS:
        if pattern.match(stripped):
            return re.sub(r"\s+", " ", stripped)

    if not strong_only and _looks_like_generic_heading(stripped):
        return stripped
    return None


def _looks_like_generic_heading(s: str) -> bool:
    if not (3 <= len(s) <= 60):
        return False
    if s[-1] in ".:;,)":
        return False
    if not s[0].isupper() or s[0].isdigit():
        return False
    if len(s.split()) > 8:
        return False
    return True


def _page_gap_lines(page: pdfplumber.page.Page, tables: list[ExtractedTable]) -> list[list[str]]:
    """Footer-stripped text lines outside every table bbox on `page`, one list per gap.

    Does *not* remove lines already claimed as a neighboring table's header/footnote — a heading
    can fall inside that claimed tail (observed: "Note 4 – ..." on page 13 sits within the last 6
    lines captured as the following table's header). Callers must still scan claimed lines for
    headings so `section` stays correct, while excluding them from buffered chunk *content* so
    narrative chunks don't duplicate table context. See `_gap_claim_counts`.
    """
    cursor = 0.0
    bounds: list[tuple[float, float]] = []
    for table in tables:
        bounds.append((cursor, table.bbox[1]))
        cursor = table.bbox[3]
    bounds.append((cursor, page.height))

    gaps: list[list[str]] = []
    for top, bottom in bounds:
        if bottom <= top:
            gaps.append([])
            continue
        text = page.crop((0, top, page.width, bottom)).extract_text() or ""
        lines = [
            line.strip()
            for line in text.split("\n")
            if line.strip() and not FOOTER_RE.match(line.strip())
        ]
        gaps.append(lines)
    return gaps


def _gap_claim_counts(i: int, n_lines: int, tables: list[ExtractedTable]) -> tuple[int, int]:
    """(skip_head, skip_tail) line counts already claimed by neighboring tables' header/footnote,
    for gap index `i` out of `len(tables) + 1` gaps."""
    skip_tail = 0
    if i < len(tables) and tables[i].header_text:
        skip_tail = min(n_lines, len(tables[i].header_text.split("\n")))
    skip_head = 0
    if i > 0 and tables[i - 1].footnote_text:
        skip_head = min(n_lines - skip_tail, len(tables[i - 1].footnote_text.split("\n")))
    return skip_head, skip_tail


def _hard_split(text: str, max_chars: int, overlap_chars: int) -> list[str]:
    """Split `text` on whitespace boundaries when it has no usable line breaks to split on."""
    parts: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            space = text.rfind(" ", start, end)
            if space > start:
                end = space
        parts.append(text[start:end].strip())
        next_start = end - overlap_chars
        start = next_start if next_start > start else end
    return [p for p in parts if p]


def split_by_size(text: str, max_chars: int, overlap_chars: int) -> list[str]:
    """Split `text` into pieces no larger than ~max_chars, on line boundaries with overlap."""
    if len(text) <= max_chars:
        return [text]

    lines = text.split("\n")
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for line in lines:
        line_len = len(line) + 1
        if current and current_len + line_len > max_chars:
            chunks.append("\n".join(current))
            overlap_lines: list[str] = []
            overlap_len = 0
            for prev_line in reversed(current):
                if overlap_len + len(prev_line) + 1 > overlap_chars:
                    break
                overlap_lines.insert(0, prev_line)
                overlap_len += len(prev_line) + 1
            current, current_len = overlap_lines, overlap_len
        current.append(line)
        current_len += line_len
    if current:
        chunks.append("\n".join(current))

    result: list[str] = []
    for piece in chunks:
        if len(piece) <= max_chars * 1.5:
            result.append(piece)
        else:
            result.extend(_hard_split(piece, max_chars, overlap_chars))
    return result


class _NarrativeChunker:
    """Stateful accumulator: scans narrative lines across the whole document in reading order,
    tracking the current section and emitting Chunks whenever a heading, a table boundary, or a
    size limit forces a flush.

    Flushing at table boundaries (not just headings) keeps the returned chunk list in true
    document reading order — a narrative chunk never silently spans across an intervening table —
    and lets a caller collect chunks into one list in exactly the order they're produced.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._section = "Front Matter"
        self._buffer: list[str] = []
        self._page: int | None = None
        self._seq = 0

    def process_segment(
        self, page_number: int, lines: list[str], skip_head: int = 0, skip_tail: int = 0
    ) -> list[Chunk]:
        """Scan `lines` for headings (updating section), buffering all but the first
        `skip_head` / last `skip_tail` lines as chunk content — those are already captured as a
        neighboring table's header/footnote text and would otherwise be duplicated.
        """
        emitted: list[Chunk] = []
        n = len(lines)
        tail_start = n - skip_tail
        for idx, line in enumerate(lines):
            is_claimed = idx < skip_head or idx >= tail_start
            heading = detect_heading(line, strong_only=is_claimed)
            if heading:
                emitted.extend(self.flush())
                self._section = heading
            if skip_head <= idx < tail_start:
                self._page = page_number
                self._buffer.append(line)
        return emitted

    def current_section(self) -> str:
        return self._section

    def flush(self) -> list[Chunk]:
        if not self._buffer or self._page is None:
            self._buffer = []
            return []
        block = "\n".join(self._buffer).strip()
        self._buffer = []
        if not block:
            return []
        emitted: list[Chunk] = []
        for piece in split_by_size(block, self._settings.chunk_max_chars, self._settings.chunk_overlap_chars):
            self._seq += 1
            emitted.append(
                Chunk(
                    id=f"p{self._page:02d}-n{self._seq:03d}",
                    page=self._page,
                    section=self._section,
                    element_type="narrative",
                    text=piece,
                )
            )
        return emitted


def chunk_document(settings: Settings | None = None) -> list[Chunk]:
    """Extract, section-tag, and chunk the whole PDF into an ordered list of Chunks, in true
    document reading order (page by page, top to bottom, tables interleaved with narrative)."""
    settings = settings or get_settings()
    narrative = _NarrativeChunker(settings)
    all_chunks: list[Chunk] = []
    table_seq = 0

    with pdfplumber.open(settings.pdf_path) as pdf:
        for page_number, page in enumerate(pdf.pages, start=1):
            tables = extract_tables_for_page(page, page_number)
            gaps = _page_gap_lines(page, tables)

            prev_fiscal_period: str | None = None
            for i, table in enumerate(tables):
                skip_head, skip_tail = _gap_claim_counts(i, len(gaps[i]), tables)
                all_chunks.extend(
                    narrative.process_segment(page_number, gaps[i], skip_head, skip_tail)
                )
                all_chunks.extend(narrative.flush())
                table_seq += 1

                fiscal_period = parse_fiscal_period(table.header_text)
                if fiscal_period is None and i > 0 and prev_fiscal_period is not None:
                    header_lines = len(table.header_text.split("\n")) if table.header_text else 0
                    if header_lines <= _UNINFORMATIVE_HEADER_MAX_LINES:
                        # pdfplumber sometimes splits one logical table into two detected regions
                        # with no lead-in of its own (verified: page 20's "Gross margin
                        # percentage:" table, a continuation of the "Gross margin:" dollar-amount
                        # table right above it) — inherit the period from the table it continues.
                        fiscal_period = prev_fiscal_period
                prev_fiscal_period = fiscal_period

                all_chunks.append(
                    Chunk(
                        id=f"p{page_number:02d}-t{table_seq:03d}",
                        page=page_number,
                        section=narrative.current_section(),
                        element_type="table",
                        text=table.to_text(),
                        fiscal_period=fiscal_period,
                    )
                )
            last = len(gaps) - 1
            skip_head, skip_tail = _gap_claim_counts(last, len(gaps[last]), tables)
            all_chunks.extend(
                narrative.process_segment(page_number, gaps[last], skip_head, skip_tail)
            )

    all_chunks.extend(narrative.flush())
    return all_chunks


if __name__ == "__main__":
    result = chunk_document()
    n_narrative = sum(1 for c in result if c.element_type == "narrative")
    n_table = sum(1 for c in result if c.element_type == "table")
    print(f"Total chunks: {len(result)} ({n_narrative} narrative, {n_table} table)")
    print()
    print("--- Sample: first 5 narrative chunks ---")
    for c in [c for c in result if c.element_type == "narrative"][:5]:
        preview = c.text.replace("\n", " ")[:100]
        print(f"[{c.id}] page={c.page} section={c.section!r}\n  {preview!r}")
    print()
    print("--- Pages 9, 11-16: chunk sequence (spot-check no cross-Note fusion) ---")
    for c in result:
        if c.page == 9 or 11 <= c.page <= 16:
            preview = c.text.replace("\n", " ")[:70]
            print(f"[{c.id}] page={c.page} type={c.element_type} section={c.section!r} :: {preview!r}")
