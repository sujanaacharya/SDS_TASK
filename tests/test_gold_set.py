"""Schema validation for eval/gold_qa.yaml — catches a malformed gold item before it silently
breaks the evaluation script, and needs no LLM call to check.
"""

from __future__ import annotations

from pathlib import Path

import yaml

_GOLD_PATH = Path(__file__).resolve().parent.parent / "eval" / "gold_qa.yaml"
_VALID_CATEGORIES = {"narrative_lookup", "table_lookup", "cross_reasoning", "unanswerable"}
_REQUIRED_FIELDS = {
    "id",
    "category",
    "question",
    "is_answerable",
    "expected_answer",
    "expected_source_pages",
    "expected_figures",
}


def _load_gold_set() -> dict:
    with _GOLD_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def test_gold_set_file_exists_and_is_versioned():
    data = _load_gold_set()
    assert "version" in data
    assert isinstance(data["version"], int)
    assert "questions" in data


def test_gold_set_has_roughly_twenty_questions():
    data = _load_gold_set()
    assert 18 <= len(data["questions"]) <= 24


def test_every_question_has_required_fields():
    data = _load_gold_set()
    for q in data["questions"]:
        missing = _REQUIRED_FIELDS - q.keys()
        assert not missing, f"{q.get('id', '?')} missing fields: {missing}"


def test_question_ids_are_unique():
    data = _load_gold_set()
    ids = [q["id"] for q in data["questions"]]
    assert len(ids) == len(set(ids))


def test_categories_are_valid_and_all_represented():
    data = _load_gold_set()
    categories = {q["category"] for q in data["questions"]}
    assert categories <= _VALID_CATEGORIES
    assert categories == _VALID_CATEGORIES  # every category has at least one question


def test_source_pages_are_within_document_range():
    data = _load_gold_set()
    for q in data["questions"]:
        for page in q["expected_source_pages"]:
            assert 1 <= page <= 28, f"{q['id']}: page {page} out of range"


def test_unanswerable_questions_have_no_source_pages():
    data = _load_gold_set()
    for q in data["questions"]:
        if q["category"] == "unanswerable":
            assert q["is_answerable"] is False
            assert q["expected_source_pages"] == []
        else:
            assert q["is_answerable"] is True
            assert q["expected_source_pages"], f"{q['id']}: answerable question with no source pages"


def test_table_and_cross_reasoning_questions_have_expected_figures():
    """Categories that hinge on specific numbers should carry expected_figures for the
    correctness rubric in docs/02-evaluation-plan.md to check against."""
    data = _load_gold_set()
    for q in data["questions"]:
        if q["category"] in ("table_lookup", "cross_reasoning"):
            assert q["expected_figures"], f"{q['id']}: missing expected_figures"
