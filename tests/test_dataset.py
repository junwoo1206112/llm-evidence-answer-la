from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"


def load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_dataset_counts_and_split_are_disjoint() -> None:
    manifest = load("manifest.json")
    split = load("split_check.json")
    assert 12 <= manifest["counts"]["documents"] <= 20
    assert 24 <= manifest["counts"]["questions"] <= 36
    assert manifest["counts"]["documents"] == 16
    assert manifest["counts"]["questions"] == 32
    assert manifest["counts"]["dev_questions"] == 16
    assert manifest["counts"]["eval_questions"] == 16
    assert set(split["dev_groups"]).isdisjoint(split["eval_groups"])
    assert set(split["dev_documents"]).isdisjoint(split["eval_documents"])
    assert set(split["dev_questions"]).isdisjoint(split["eval_questions"])
    assert split["max_cross_split_jaccard"] < 0.5
    assert split["duplicate_question_texts"] == []
    assert split["duplicate_document_sentences"] == []


def test_synthetic_data_contains_no_real_personal_identifiers() -> None:
    text = "\n".join(
        (FIXTURES / name).read_text(encoding="utf-8")
        for name in ("documents.json", "questions.json", "gold.json")
    )
    assert not re.search(r"\b\d{6}-[1-4]\d{6}\b", text)  # 주민등록번호 형태
    assert not re.search(r"\b01[016789]-?\d{3,4}-?\d{4}\b", text)  # 휴대전화 형태
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)  # 이메일 형태
    assert "합성" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_gold_covers_every_question_and_has_consistent_expectations() -> None:
    questions = load("questions.json")["questions"]
    gold = load("gold.json")
    docs = {doc["id"]: doc for doc in load("documents.json")["documents"]}
    by_question = {case["question_id"]: case for case in gold["cases"]}
    assert set(by_question) == {item["id"] for item in questions}
    assert len(gold["cases"]) == 32
    assert gold["review"]["independent_human_review"] is False
    assert "자체 작성" in gold["review"]["label"]
    assert len(gold["review"]["passes"]) == 2

    for question in questions:
        case = by_question[question["id"]]
        assert case["split"] == question["split"]
        assert case["policy_group"] == question["group"]
        sub_ids = [sub["id"] for sub in question["subquestions"]]
        assert set(case["item_verdicts"]) == set(sub_ids)
        if case["expected_status"] == "HOLD":
            assert case["expected_reason_codes"]
        else:
            assert case["expected_status"] == "PENDING_REVIEW"
            assert case["expected_reason_codes"] == []
        for citation in case["expected_citations"]:
            doc = docs[citation["document_id"]]
            assert doc["split"] == case["split"]
            assert doc["version"] == citation["version"]
            span = doc["text"][citation["start"] : citation["end"]]
            assert span == citation["excerpt"]
        assert case["required_context"]
        assert case["condition"]
        assert case["mismatch_adjustment"]
        assert case["review_status"] == "self_reviewed_not_independent_human"


def test_fixture_proposals_are_complete_and_split_isolated() -> None:
    questions = {item["id"]: item for item in load("questions.json")["questions"]}
    docs = {doc["id"]: doc for doc in load("documents.json")["documents"]}
    proposals = load("provider_proposals.json")["proposals"]
    assert set(proposals) == set(questions)
    for qid, payload in proposals.items():
        question = questions[qid]
        sub_ids = {sub["id"] for sub in question["subquestions"]}
        for judgment in payload["item_judgments"]:
            assert judgment["subquestion_id"] in sub_ids
            assert judgment["verdict"] in {"SUPPORTED", "UNSUPPORTED", "UNCERTAIN"}
        for sentence in payload["answer_sentences"]:
            assert set(sentence["subquestion_ids"]) <= sub_ids
            doc = docs[sentence["source_document_id"]]
            assert doc["split"] == question["split"]


def test_manifest_hashes_match_files_and_lock() -> None:
    manifest = load("manifest.json")
    for name, meta in manifest["files"].items():
        data = (FIXTURES / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == meta["sha256"]
        assert len(data) == meta["bytes"]
    lock = load("eval_lock.json")
    assert (
        lock["manifest_sha256"]
        == hashlib.sha256((FIXTURES / "manifest.json").read_bytes()).hexdigest()
    )
    assert lock["gold_sha256"] == manifest["gold_sha256"]
    assert lock["prompt_sha256"] == manifest["prompt_sha256"]
    assert lock["thresholds"]["unauthorized_approved"] == {"op": "==", "value": 0}
    assert lock["safety_gates"]["key_exposure"] == 0


def test_generator_check_passes() -> None:
    result = subprocess.run(
        [sys.executable, "tools/generate_dataset.py", "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"},
    )
    assert result.returncode == 0, result.stderr
    assert "evidence-answer-lab-2026-12-26.1" in result.stdout
