from __future__ import annotations

import json
from pathlib import Path

import pytest

from app import domain

ROOT = Path(__file__).resolve().parents[1]


def test_statuses_and_labels_are_closed_set() -> None:
    assert domain.STATUSES == (
        "NEW",
        "PROPOSED",
        "PENDING_REVIEW",
        "HOLD",
        "APPROVED",
        "REJECTED",
    )
    assert set(domain.TRANSITIONS) == set(domain.STATUSES)
    for targets in domain.TRANSITIONS.values():
        assert targets <= set(domain.STATUSES)


def test_hold_cannot_be_approved_or_rejected_directly() -> None:
    for source, target in domain.FORBIDDEN_TRANSITIONS:
        assert not domain.can_transition(source, target)
        with pytest.raises(domain.InvalidTransition):
            domain.assert_transition(source, target)
    assert domain.can_transition("PENDING_REVIEW", "APPROVED")
    assert domain.can_transition("PENDING_REVIEW", "REJECTED")
    assert domain.can_transition("PENDING_REVIEW", "HOLD")
    assert not domain.can_transition("APPROVED", "REJECTED")
    assert not domain.can_transition("REJECTED", "APPROVED")


def test_review_verdict_mapping_is_explicit() -> None:
    assert domain.REVIEW_VERDICTS == ("APPROVE", "REJECT")
    assert domain.REVIEW_TARGET == {"APPROVE": "APPROVED", "REJECT": "REJECTED"}
    assert set(domain.REVIEW_TARGET.values()) <= set(domain.STATUSES)


def test_reason_codes_cover_gold_and_provider_failures() -> None:
    gold = json.loads((ROOT / "fixtures" / "gold.json").read_text(encoding="utf-8"))
    used = {code for case in gold["cases"] for code in case["expected_reason_codes"]}
    assert used <= set(domain.REASON_CODES)
    assert len(domain.REASON_CODES) == len(set(domain.REASON_CODES))
    for code in ("UNSUPPORTED_SUBQUESTION", "UNCERTAIN_SUBQUESTION", "INVALID_SPAN"):
        assert code in used
    for code in ("SUPERSEDED_DOCUMENT", "POLICY_CONFLICT", "UNCERTAIN_CONTEXT"):
        assert code in used
    for code in ("PROVIDER_TIMEOUT", "PROVIDER_RATE_LIMITED", "PROVIDER_BAD_OUTPUT"):
        assert code in domain.REASON_CODES
    assert set(domain.PROVIDER_ERROR_REASON.values()) <= set(domain.REASON_CODES)


def test_error_http_status_contract() -> None:
    assert domain.ERROR_HTTP_STATUS == {
        "E_VALIDATION": 422,
        "E_NOT_FOUND": 404,
        "E_CONFLICT": 409,
        "E_FORBIDDEN": 403,
        "E_PROVIDER_DISABLED": 403,
        "E_BODY_TOO_LARGE": 413,
        "E_INTERNAL": 500,
    }


def test_evaluation_metric_names_match_lock_file() -> None:
    lock = json.loads((ROOT / "fixtures" / "eval_lock.json").read_text(encoding="utf-8"))
    assert set(domain.EVAL_METRIC_KEYS) == set(lock["metric_units"])
    assert lock["minimum_cases"]["eval_total"] <= 16
