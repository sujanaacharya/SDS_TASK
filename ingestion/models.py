"""Shared data model for a chunk, used by ingestion, indexing, and retrieval."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal


@dataclass
class Chunk:
    """A retrievable unit: either a table (never split) or a bounded narrative passage.

    `fiscal_period` is populated by ingestion/fiscal_period.py (build plan increment 4); it is
    `None` until then and for narrative chunks that don't name an explicit period.
    """

    id: str
    page: int
    section: str
    element_type: Literal["narrative", "table"]
    text: str
    fiscal_period: str | None = None


def save_chunks(chunks: list[Chunk], path: Path) -> None:
    """Persist chunks as JSONL — the on-disk source of truth read by both the lexical index and
    dense retrieval's metadata lookup, so a query never has to re-parse the PDF."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for chunk in chunks:
            f.write(json.dumps(asdict(chunk)) + "\n")


def load_chunks(path: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                chunks.append(Chunk(**json.loads(line)))
    return chunks
