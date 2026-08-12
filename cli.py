"""Thin CLI entry point for the AAPL 10-Q RAG system.

Two commands, matching the two things a user does with this system:
    python cli.py ingest                  # build the local index from the PDF
    python cli.py query "<question>"      # ask a question, grounded and cited

All behavior beyond argument parsing lives in the pipeline-stage packages
(ingestion/, indexing/, retrieval/, generation/); this file wires them together.
"""

from __future__ import annotations

import argparse
import sys

from config import get_settings
from indexing.pipeline import run_ingest as _run_ingest
from retrieval.pipeline import retrieve


def run_ingest(args: argparse.Namespace) -> None:
    settings = get_settings()
    count = _run_ingest(settings)
    print(f"Indexed {count} chunks into {settings.chroma_dir} (collection: {settings.chroma_collection_name})")


def _print_retrieved(chunks) -> None:
    for c in chunks:
        period = f", period: {c.fiscal_period}" if c.fiscal_period else ""
        print(f"[{c.id}] page={c.page} type={c.element_type} section={c.section!r}{period}")
        preview = c.text if len(c.text) <= 300 else c.text[:300] + "..."
        print(preview)
        print("---")


def run_query(args: argparse.Namespace) -> None:
    settings = get_settings()
    chunks = retrieve(args.question, settings, top_k=args.k)

    if args.retrieve_only:
        _print_retrieved(chunks)
        return

    from generation.answer import generate_answer

    print(generate_answer(args.question, chunks, settings))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cli.py",
        description="RAG system over the Apple Inc. Q3 FY2022 Form 10-Q.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    ingest_parser = subparsers.add_parser("ingest", help="Extract, chunk, embed, and index the PDF.")
    ingest_parser.set_defaults(func=run_ingest)

    query_parser = subparsers.add_parser("query", help="Ask a question about the filing.")
    query_parser.add_argument("question", type=str, help="The question to ask.")
    query_parser.add_argument(
        "--retrieve-only",
        action="store_true",
        help="Print retrieved chunks only; skip the LLM generation call.",
    )
    query_parser.add_argument(
        "--k",
        type=int,
        default=None,
        help="Override the configured retrieval top-k for this query.",
    )
    query_parser.set_defaults(func=run_query)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    sys.exit(main())
