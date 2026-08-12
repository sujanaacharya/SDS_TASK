"""Grounded answer generation: builds a citation-and-refusal-enforcing prompt from retrieved
chunks and calls the configured LLM. See docs/01-architecture.md "9. Generation".
"""

from __future__ import annotations

from config import Settings, get_settings
from generation.llm import complete
from ingestion.models import Chunk

_INSTRUCTIONS = """You are answering questions about Apple Inc.'s Form 10-Q for the fiscal quarter ended June 25, 2022, using ONLY the excerpts below — not any outside knowledge about Apple.

Rules:
1. Answer using only the provided excerpts. If they do not contain the answer, say so explicitly (for example: "This document does not contain that information") rather than guessing.
2. Cite the page number(s) your answer is drawn from, e.g. "(page 4)".
3. If the question requires a numeric computation (e.g. a year-over-year change), first state the exact source figures you are using, with their fiscal period, and only then give the computed result — never give a computed number without also showing the figures it came from.
4. Excerpts tagged [type: table] contain structured financial data; treat their rows and columns as the authoritative source for any figures, not paraphrased narrative."""


def _format_chunk(chunk: Chunk) -> str:
    period = f", period: {chunk.fiscal_period}" if chunk.fiscal_period else ""
    header = f"[page {chunk.page}, type: {chunk.element_type}, section: {chunk.section}{period}]"
    return f"{header}\n{chunk.text}"


def build_prompt(question: str, chunks: list[Chunk]) -> str:
    if not chunks:
        context = "(no excerpts retrieved)"
    else:
        context = "\n\n---\n\n".join(_format_chunk(c) for c in chunks)
    return f"{_INSTRUCTIONS}\n\nEXCERPTS:\n\n{context}\n\nQUESTION: {question}\n\nANSWER:"


def generate_answer(question: str, chunks: list[Chunk], settings: Settings | None = None) -> str:
    settings = settings or get_settings()
    prompt = build_prompt(question, chunks)
    return complete(prompt, settings)
