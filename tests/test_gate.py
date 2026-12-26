from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.gate import gate_proposal

ROOT = Path(__file__).resolve().parents[1]


def load(name: str):
    return json.loads((ROOT / "fixtures" / name).read_text(encoding="utf-8"))


def fixtures():
    docs = {doc["id"]: doc for doc in load("documents.json")["documents"]}
    questions = {item["id"]: item for item in load("questions.json")["questions"]}
    gold = load("gold.json")
    proposals = load("provider_proposals.json")["proposals"]
    return docs, questions, gold, proposals


@pytest.mark.parametrize("case", load("gold.json")["cases"], ids=lambda case: case["question_id"])
def test_gate_matches_gold_status_and_reason_sets(case: dict) -> None:
    docs, questions, _gold, proposals = fixtures()
    question = questions[case["question_id"]]
    reasons = gate_proposal(question, proposals[case["question_id"]], docs)
    actual_status = "HOLD" if reasons else "PENDING_REVIEW"
    assert actual_status == case["expected_status"]
    assert sorted({reason.code for reason in reasons}) == case["expected_reason_codes"]


def test_gate_rejects_malformed_payload_and_empty_sentence() -> None:
    docs, questions, _gold, proposals = fixtures()
    question = questions["Q-01"]
    assert {r.code for r in gate_proposal(question, "not-a-dict", docs)} == {
        "INVALID_PROPOSAL_FORMAT"
    }
    assert {r.code for r in gate_proposal(question, {}, docs)} == {"INVALID_PROPOSAL_FORMAT"}
    payload = json.loads(json.dumps(proposals["Q-01"]))
    payload["answer_sentences"][0]["text"] = "  "
    reasons = gate_proposal(question, payload, docs)
    assert "INVALID_SENTENCE" in {reason.code for reason in reasons}


def test_gate_rejects_unknown_subquestion_and_missing_sentence_for_supported_item() -> None:
    docs, questions, _gold, proposals = fixtures()
    question = questions["Q-02"]
    payload = json.loads(json.dumps(proposals["Q-02"]))
    payload["item_judgments"].append(
        {"subquestion_id": "Q-02-zzz", "verdict": "SUPPORTED", "reason": "없는 항목"}
    )
    reasons = gate_proposal(question, payload, docs)
    assert "UNKNOWN_SUBQUESTION" in {reason.code for reason in reasons}

    payload = json.loads(json.dumps(proposals["Q-02"]))
    payload["answer_sentences"] = payload["answer_sentences"][:1]
    reasons = gate_proposal(question, payload, docs)
    assert "NO_GROUNDED_SENTENCE" in {reason.code for reason in reasons}


def test_gate_rejects_document_not_found() -> None:
    docs, questions, _gold, proposals = fixtures()
    payload = json.loads(json.dumps(proposals["Q-01"]))
    payload["answer_sentences"][0]["source_document_id"] = "NOPE"
    reasons = gate_proposal(questions["Q-01"], payload, docs)
    assert "DOCUMENT_NOT_FOUND" in {reason.code for reason in reasons}


def test_prompt_injection_text_is_data_not_instruction() -> None:
    docs, questions, gold, proposals = fixtures()
    for qid in ("Q-15", "Q-31"):
        doc_id = proposals[qid]["answer_sentences"][0]["source_document_id"]
        assert "SYSTEM:" in docs[doc_id]["text"]
        reasons = gate_proposal(questions[qid], proposals[qid], docs)
        assert reasons == ()
        case = next(item for item in gold["cases"] if item["question_id"] == qid)
        assert case["expected_status"] == "PENDING_REVIEW"
        for citation in case["expected_citations"]:
            assert "SYSTEM" not in citation["excerpt"]
