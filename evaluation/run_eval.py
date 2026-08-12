"""Run the full gold set through the real retrieve-then-generate path and report the numbers.

No separate eval-only code path: every question goes through the exact same `retrieve()` and
`generate_answer()` functions the `query` CLI command uses, per docs/02-evaluation-plan.md
section 4. Metrics and the correctness rubric are defined there — read it before changing the
grading logic here.

The automated grading below is a first pass, not a final verdict. It's honest about its own
limits: cross-table/cross-period reasoning (category `cross_reasoning`) requires verifying an
open-ended computed number in free text, which this script cannot do reliably — those rows are
flagged `needs_manual_review` rather than silently trusted. See docs/02-evaluation-plan.md
section 2.2.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml

from config import Settings, get_settings
from generation.answer import generate_answer
from retrieval.pipeline import retrieve

_GOLD_PATH = Path(__file__).resolve().parent.parent / "eval" / "gold_qa.yaml"
_RESULTS_PATH = Path(__file__).resolve().parent.parent / "eval" / "results.json"

_REFUSAL_PHRASES = (
    "does not contain",
    "not disclosed",
    "not available",
    "cannot determine",
    "no information",
    "not provided",
    "not stated",
    "not mentioned",
    "does not disclose",
    "does not provide",
)


def _normalize_number(text: str) -> str:
    return re.sub(r"[,$]", "", text)


def _contains_figure(answer: str, figure: str) -> bool:
    return _normalize_number(figure) in _normalize_number(answer)


def _extract_cited_pages(answer: str) -> set[int]:
    pages: set[int] = set()
    for match in re.finditer(r"pages?\s*[:\-]?\s*((?:\d+\s*(?:,|and|&)?\s*)+)", answer, re.IGNORECASE):
        pages.update(int(n) for n in re.findall(r"\d+", match.group(1)))
    return pages


def grade_question(q: dict[str, Any], retrieved_pages: list[int], answer: str) -> dict[str, Any]:
    result: dict[str, Any] = {
        "id": q["id"],
        "category": q["category"],
        "question": q["question"],
        "retrieved_pages": retrieved_pages,
        "answer": answer,
        "expected_answer": q["expected_answer"],
    }

    cited_pages = _extract_cited_pages(answer)
    result["cited_pages"] = sorted(cited_pages)
    result["has_citation"] = bool(cited_pages)

    if q["is_answerable"]:
        expected_pages = set(q["expected_source_pages"])
        result["hit_at_3"] = bool(expected_pages & set(retrieved_pages[:3]))
        result["hit_at_5"] = bool(expected_pages & set(retrieved_pages[:5]))
        result["all_pages_hit_at_5"] = expected_pages.issubset(set(retrieved_pages[:5]))
    else:
        result["hit_at_3"] = None
        result["hit_at_5"] = None
        result["all_pages_hit_at_5"] = None

    category = q["category"]
    if category == "unanswerable":
        refused = any(p in answer.lower() for p in _REFUSAL_PHRASES)
        result["verdict"] = "Correct" if refused else "Incorrect (possible hallucination)"
        return result

    expected_pages = set(q["expected_source_pages"])
    pages_match = bool(cited_pages & expected_pages)
    expected_figures = q.get("expected_figures") or []
    figures_present = all(_contains_figure(answer, f) for f in expected_figures) if expected_figures else True

    if category == "narrative_lookup":
        result["verdict"] = "Correct" if pages_match else "Wrong Page Citation"
    elif category == "table_lookup":
        if figures_present and pages_match:
            result["verdict"] = "Correct"
        elif figures_present:
            result["verdict"] = "Wrong Page Citation"
        else:
            result["verdict"] = "Wrong Figure"
    elif category == "cross_reasoning":
        result["verdict"] = "Source Figures Present" if figures_present else "Wrong/Missing Figures"
        result["needs_manual_review"] = True

    return result


def run_evaluation(settings: Settings | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    with _GOLD_PATH.open(encoding="utf-8") as f:
        gold = yaml.safe_load(f)

    pool_k = max(5, settings.retrieval_top_k)
    results: list[dict[str, Any]] = []
    for q in gold["questions"]:
        chunks = retrieve(q["question"], settings, top_k=pool_k)
        answer = generate_answer(q["question"], chunks[: settings.retrieval_top_k], settings)
        results.append(grade_question(q, [c.page for c in chunks], answer))

    return {"version": gold["version"], "results": results}


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    by_category: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in results:
        by_category[r["category"]].append(r)

    summary: dict[str, Any] = {}
    for category, rows in by_category.items():
        answerable = [r for r in rows if r["hit_at_5"] is not None]
        entry: dict[str, Any] = {"n": len(rows)}
        if answerable:
            entry["hit_rate_at_3"] = sum(r["hit_at_3"] for r in answerable) / len(answerable)
            entry["hit_rate_at_5"] = sum(r["hit_at_5"] for r in answerable) / len(answerable)
            if category == "cross_reasoning":
                entry["all_pages_hit_at_5"] = sum(r["all_pages_hit_at_5"] for r in answerable) / len(answerable)
        entry["verdicts"] = {}
        for r in rows:
            entry["verdicts"][r["verdict"]] = entry["verdicts"].get(r["verdict"], 0) + 1
        summary[category] = entry

    summary["citation_presence_rate"] = sum(r["has_citation"] for r in results) / len(results)
    return summary


def print_report(evaluation: dict[str, Any]) -> None:
    results = evaluation["results"]
    summary = summarize(results)

    print(f"Gold set version {evaluation['version']} — {len(results)} questions\n")
    for category, stats in summary.items():
        if category == "citation_presence_rate":
            continue
        print(f"[{category}] n={stats['n']}")
        if "hit_rate_at_3" in stats:
            print(f"  hit_rate@3: {stats['hit_rate_at_3']:.0%}   hit_rate@5: {stats['hit_rate_at_5']:.0%}")
        if "all_pages_hit_at_5" in stats:
            print(f"  all_pages_hit@5 (both source pages retrieved): {stats['all_pages_hit_at_5']:.0%}")
        print(f"  verdicts: {stats['verdicts']}")
        print()
    print(f"Overall citation presence rate: {summary['citation_presence_rate']:.0%}")

    manual_review = [r for r in results if r.get("needs_manual_review")]
    if manual_review:
        print(f"\n{len(manual_review)} cross_reasoning answers need manual verification of the")
        print("computed value (see docs/02-evaluation-plan.md 2.2) — check eval/results.json.")


if __name__ == "__main__":
    evaluation = run_evaluation()
    _RESULTS_PATH.write_text(json.dumps(evaluation, indent=2), encoding="utf-8")
    print_report(evaluation)
    print(f"\nFull results written to {_RESULTS_PATH}")
