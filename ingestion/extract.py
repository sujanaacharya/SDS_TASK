"""Raw PDF extraction: per-page text and table cell grids, no structural interpretation yet.

This is intentionally the "dumb" first pass — see docs/03-build-plan.md increment 1. Table header
capture, footnote capture, and column normalization happen in ingestion/tables.py (increment 2);
narrative chunking happens in ingestion/chunker.py (increment 3). Keeping this stage dumb makes it
easy to diff its output against the ground truth recorded in docs/00-document-analysis.md.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import pdfplumber

from config import Settings, get_settings


@dataclass
class RawTable:
    """One table as pdfplumber's ruling-line detector found it, before any normalization."""

    bbox: tuple[float, float, float, float]
    rows: list[list[str | None]]


@dataclass
class RawPage:
    """One PDF page: full extracted text plus every table detected on it."""

    page_number: int  # 1-indexed, matches citations shown to the user
    text: str
    tables: list[RawTable]


def extract_raw_pages(pdf_path: Path) -> list[RawPage]:
    """Extract text and table grids from every page of `pdf_path`, in page order."""
    pages: list[RawPage] = []
    with pdfplumber.open(pdf_path) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            raw_tables = [
                RawTable(bbox=tuple(round(v, 2) for v in table.bbox), rows=table.extract())
                for table in page.find_tables()
            ]
            pages.append(RawPage(page_number=i, text=text, tables=raw_tables))
    return pages


def save_raw_pages(pages: list[RawPage], out_path: Path) -> None:
    """Write extracted pages to `out_path` as JSON, creating parent directories if needed."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = [asdict(page) for page in pages]
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def run(settings: Settings | None = None) -> list[RawPage]:
    settings = settings or get_settings()
    pages = extract_raw_pages(settings.pdf_path)
    save_raw_pages(pages, settings.extracted_raw_path)
    return pages


if __name__ == "__main__":
    result_pages = run()
    total_tables = sum(len(p.tables) for p in result_pages)
    print(f"Extracted {len(result_pages)} pages, {total_tables} raw tables.")
    print(f"Wrote {get_settings().extracted_raw_path}")
