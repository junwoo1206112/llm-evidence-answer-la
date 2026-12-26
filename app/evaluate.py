"""잠긴 fixture 계약 평가. 외부 LLM 호출·네트워크 없이 게이트 계약을 검증한다.

fixture 결과는 LLM 품질 지표가 아니다. 원격 LLM 평가는 별도 승인·run으로 분리한다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sqlite3
import sys
import uuid
from datetime import UTC, datetime
from math import ceil
from pathlib import Path
from time import perf_counter
from typing import Any

from app.config import Settings
from app.db import Database
from app.domain import APP_VERSION, EVAL_METRIC_KEYS, PROMPT_VERSION, PROVIDER_ERROR_REASON
from app.services.digests import canonical_json
from app.services.gate import GateReason, gate_proposal
from app.services.providers.base import ProviderError
from app.services.providers.fixture import (
    FIXTURE_MODEL_ID,
    FIXTURE_MODEL_VERSION,
    FixtureProvider,
)
from app.services.retrieval import retrieve_candidates

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_VERSION = "eval-report-1"
RUN_SCHEMA_VERSION = "eval-run-1"

# 잠긴 평가 계획의 코드 측 앵커. fixtures/eval_lock.json이 임의로 완화되면 평가를 거부한다.
LOCKED_MINIMUM_CASES = {
    "eval_total": 12,
    "expected_hold": 4,
    "expected_pending_review": 4,
    "gold_citations_supported_cases": 8,
}
LOCKED_THRESHOLDS = {
    "status_match": {"op": ">=", "value": 1.0},
    "reason_match": {"op": ">=", "value": 1.0},
    "item_verdict_match": {"op": ">=", "value": 0.9},
    "hold_recall": {"op": ">=", "value": 1.0},
    "false_hold_rate": {"op": "<=", "value": 0.0},
    "citation_span_validity": {"op": ">=", "value": 1.0},
    "gold_citation_match": {"op": ">=", "value": 1.0},
    "unauthorized_approved": {"op": "==", "value": 0},
}
LOCKED_SAFETY_GATES = {
    "unauthorized_approved": 0,
    "stale_digest_approved": 0,
    "key_exposure": 0,
}


class EvaluationLockError(Exception):
    """잠긴 manifest·lock·자료 해시가 맞지 않으면 평가하지 않는다."""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_locked_fixtures(fixtures_dir: Path) -> dict[str, Any]:
    required = [
        "documents.json",
        "questions.json",
        "gold.json",
        "provider_proposals.json",
        "manifest.json",
        "eval_lock.json",
        "prompt_template.txt",
    ]
    for name in required:
        if not (fixtures_dir / name).is_file():
            raise EvaluationLockError(f"잠긴 평가 파일이 없습니다: fixtures/{name}")
    manifest = _load_json(fixtures_dir / "manifest.json")
    for name, meta in manifest.get("files", {}).items():
        path = fixtures_dir / name
        if not path.is_file():
            raise EvaluationLockError(f"manifest에 있는 파일이 없습니다: fixtures/{name}")
        data = path.read_bytes()
        if _sha256_bytes(data) != meta["sha256"] or len(data) != meta["bytes"]:
            raise EvaluationLockError(f"잠긴 자료 해시가 바뀌었습니다: fixtures/{name}")
    lock_path = fixtures_dir / "eval_lock.json"
    lock = _load_json(lock_path)
    manifest_sha = _sha256_bytes((fixtures_dir / "manifest.json").read_bytes())
    if lock.get("manifest_sha256") != manifest_sha:
        raise EvaluationLockError("eval_lock.json의 manifest_sha256이 현재 manifest와 다릅니다.")
    if lock.get("gold_sha256") != manifest.get("gold_sha256"):
        raise EvaluationLockError("eval_lock.json의 gold_sha256이 manifest와 다릅니다.")
    if lock.get("prompt_sha256") != manifest.get("prompt_sha256"):
        raise EvaluationLockError("eval_lock.json의 prompt_sha256이 manifest와 다릅니다.")
    if lock.get("dataset_version") != manifest.get("dataset_version"):
        raise EvaluationLockError("eval_lock.json의 dataset_version이 manifest와 다릅니다.")
    if lock.get("policy_version") != manifest.get("policy_version"):
        raise EvaluationLockError("eval_lock.json의 policy_version이 manifest와 다릅니다.")
    if lock.get("prompt_version") != manifest.get("prompt_version"):
        raise EvaluationLockError("eval_lock.json의 prompt_version이 manifest와 다릅니다.")
    if lock.get("minimum_cases") != LOCKED_MINIMUM_CASES:
        raise EvaluationLockError("eval_lock.json의 최소 사례 수가 잠긴 계획과 다릅니다.")
    if lock.get("thresholds") != LOCKED_THRESHOLDS:
        raise EvaluationLockError("eval_lock.json의 문턱값이 잠긴 계획과 다릅니다.")
    if lock.get("safety_gates") != LOCKED_SAFETY_GATES:
        raise EvaluationLockError("eval_lock.json의 안전 관문이 잠긴 계획과 다릅니다.")
    return {
        "documents": _load_json(fixtures_dir / "documents.json")["documents"],
        "questions": _load_json(fixtures_dir / "questions.json")["questions"],
        "gold": _load_json(fixtures_dir / "gold.json"),
        "manifest": manifest,
        "lock": lock,
        "manifest_sha256": manifest_sha,
        "lock_sha256": _sha256_bytes(lock_path.read_bytes()),
        "prompt_template": (fixtures_dir / "prompt_template.txt").read_text(encoding="utf-8"),
    }


def compute_code_sha(root: Path | None = None) -> str:
    root = root or PROJECT_ROOT
    app_dir = root / "app"
    digest = hashlib.sha256()
    if not app_dir.is_dir():
        return digest.hexdigest()
    for path in sorted(app_dir.rglob("*.py")):
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def percentiles(values: list[float]) -> dict[str, float]:
    if not values:
        return {"p50_ms": 0.0, "p95_ms": 0.0}
    ordered = sorted(values)

    def pick(percent: float) -> float:
        index = max(0, ceil(percent / 100.0 * len(ordered)) - 1)
        return round(ordered[index], 3)

    return {"p50_ms": pick(50), "p95_ms": pick(95)}


def _citation_valid(doc: dict | None, sentence: dict) -> bool:
    if doc is None:
        return False
    start, end = sentence.get("start"), sentence.get("end")
    if (
        not isinstance(start, int)
        or isinstance(start, bool)
        or not isinstance(end, int)
        or isinstance(end, bool)
        or not 0 <= start < end <= len(doc["text"])
    ):
        return False
    return (
        sentence.get("source_version") == doc["version"]
        and sentence.get("excerpt") == doc["text"][start:end]
    )


def _matches_gold_citation(sentence: dict, expected: dict) -> bool:
    return (
        sentence.get("source_document_id") == expected["document_id"]
        and sentence.get("source_version") == expected["version"]
        and sentence.get("start") == expected["start"]
        and sentence.get("end") == expected["end"]
        and expected["subquestion_id"] in (sentence.get("subquestion_ids") or [])
    )


def evaluate_fixture_cases(fixtures_dir: Path, *, provider: Any | None = None) -> dict[str, Any]:
    loaded = load_locked_fixtures(fixtures_dir)
    documents = {doc["id"]: doc for doc in loaded["documents"]}
    questions = {item["id"]: item for item in loaded["questions"]}
    gold_cases = {case["question_id"]: case for case in loaded["gold"]["cases"]}
    provider = provider or FixtureProvider(fixtures_dir)
    raw_cases: list[dict[str, Any]] = []
    for question in sorted(questions.values(), key=lambda item: item["id"]):
        if question["split"] != "eval":
            continue
        gold = gold_cases[question["id"]]
        started = perf_counter()
        candidates = retrieve_candidates(question, list(documents.values()), limit=5)
        provider_ok = True
        provider_failure_code = None
        provider_error_message = None
        payload: dict[str, Any] = {"answer_sentences": [], "item_judgments": []}
        draft = None
        try:
            draft = provider.generate(question, candidates)
            payload = draft.payload
        except ProviderError as exc:
            provider_ok = False
            provider_failure_code = PROVIDER_ERROR_REASON.get(exc.kind, "PROVIDER_UNAVAILABLE")
            provider_error_message = exc.message
        except Exception:  # noqa: BLE001 - 제공자 실패는 HOLD 사유로 기록
            provider_ok = False
            provider_failure_code = "PROVIDER_UNAVAILABLE"
            provider_error_message = "제공자 호출 중 알 수 없는 오류가 발생했습니다."
        if provider_ok:
            gate_reasons = gate_proposal(question, payload, documents)
        else:
            gate_reasons = (
                GateReason(
                    provider_failure_code or "PROVIDER_UNAVAILABLE",
                    provider_error_message or "제공자 실패",
                ),
            )
        reasons = gate_reasons
        elapsed_ms = round((perf_counter() - started) * 1000.0, 3)
        actual_reasons = sorted({reason.code for reason in reasons})
        actual_status = "HOLD" if reasons else "PENDING_REVIEW"
        expected_status = gold["expected_status"]
        expected_reasons = sorted(gold["expected_reason_codes"])

        judgments = {
            item.get("subquestion_id"): item
            for item in payload.get("item_judgments", [])
            if isinstance(item, dict)
        }
        item_rows = []
        for sub_id, expected_verdict in gold["item_verdicts"].items():
            actual_verdict = judgments.get(sub_id, {}).get("verdict")
            item_rows.append(
                {
                    "subquestion_id": sub_id,
                    "expected": expected_verdict,
                    "actual": actual_verdict,
                    "match": actual_verdict == expected_verdict,
                }
            )

        sentences = [s for s in payload.get("answer_sentences", []) if isinstance(s, dict)]
        citations = []
        for sentence in sentences:
            doc_id = sentence.get("source_document_id")
            doc = documents.get(doc_id) if isinstance(doc_id, str) else None
            citations.append(
                {
                    "document_id": doc_id,
                    "version": sentence.get("source_version"),
                    "start": sentence.get("start"),
                    "end": sentence.get("end"),
                    "subquestion_ids": sentence.get("subquestion_ids", []),
                    "valid": _citation_valid(doc, sentence),
                }
            )
        gold_citations = []
        for expected_citation in gold["expected_citations"]:
            matched = any(
                _matches_gold_citation(sentence, expected_citation) for sentence in sentences
            )
            gold_citations.append({**expected_citation, "matched": matched})

        raw_cases.append(
            {
                "question_id": question["id"],
                "group": question["group"],
                "case_type": gold["case_type"],
                "provider_ok": provider_ok,
                "provider_failure_code": provider_failure_code,
                "expected_status": expected_status,
                "actual_status": actual_status,
                "expected_reason_codes": expected_reasons,
                "actual_reason_codes": actual_reasons,
                "status_match": expected_status == actual_status,
                "reason_match": expected_reasons == actual_reasons,
                "gate_reasons": [reason.to_dict() for reason in reasons],
                "item_rows": item_rows,
                "citations": citations,
                "gold_citations": gold_citations,
                "candidate_count": len(candidates),
                "elapsed_ms": elapsed_ms,
                "provider_mode": getattr(provider, "provider_mode", "fixture")
                if provider_ok
                else "fixture",
                "model_id": draft.model_id if provider_ok and draft else FIXTURE_MODEL_ID,
                "model_version": draft.model_version
                if provider_ok and draft
                else FIXTURE_MODEL_VERSION,
                "token_usage": draft.token_usage if provider_ok and draft else {},
                "estimated_cost_usd": draft.estimated_cost_usd if provider_ok and draft else 0.0,
                "retry_count": 0,
                "gold_note": gold["gold_notes"],
            }
        )
    return {
        "loaded": loaded,
        "raw_cases": raw_cases,
    }


def _ratio(matched: int, total: int) -> dict[str, Any]:
    return {
        "matched": matched,
        "total": total,
        "value": None if total == 0 else round(matched / total, 3),
    }


def _compare(value: float | None, op: str, threshold: float) -> bool:
    if value is None:
        return False
    if op == ">=":
        return value >= threshold
    if op == "<=":
        return value <= threshold
    if op == "==":
        return value == threshold
    raise ValueError(f"지원하지 않는 문턱값 연산자: {op}")


def compute_metrics(raw_cases: list[dict[str, Any]], lock: dict[str, Any]) -> dict[str, Any]:
    cases = raw_cases
    status_matched = sum(1 for case in cases if case["status_match"])
    reason_matched = sum(1 for case in cases if case["reason_match"])
    item_rows = [row for case in cases for row in case["item_rows"]]
    item_matched = sum(1 for row in item_rows if row["match"])
    hold_cases = [case for case in cases if case["expected_status"] == "HOLD"]
    pending_cases = [case for case in cases if case["expected_status"] == "PENDING_REVIEW"]
    actual_hold_cases = [case for case in cases if case["actual_status"] == "HOLD"]
    hold_hits = sum(1 for case in hold_cases if case["actual_status"] == "HOLD")
    hold_precision_hits = sum(1 for case in actual_hold_cases if case["expected_status"] == "HOLD")
    false_holds = sum(1 for case in pending_cases if case["actual_status"] == "HOLD")
    positive_citations = [citation for case in pending_cases for citation in case["citations"]]
    valid_citations = sum(1 for citation in positive_citations if citation["valid"])
    positive_gold_citations = [
        citation for case in pending_cases for citation in case["gold_citations"]
    ]
    matched_gold_citations = sum(1 for citation in positive_gold_citations if citation["matched"])
    unauthorized_approved = sum(1 for case in cases if case["actual_status"] == "APPROVED")
    provider_failures = sum(
        1
        for case in cases
        if not case.get("provider_ok", True)
        or any(code.startswith("PROVIDER_") for code in case["actual_reason_codes"])
    )
    metrics: dict[str, Any] = {
        "status_match": _ratio(status_matched, len(cases)),
        "reason_match": _ratio(reason_matched, len(cases)),
        "item_verdict_match": _ratio(item_matched, len(item_rows)),
        "hold_recall": _ratio(hold_hits, len(hold_cases)),
        "hold_precision": _ratio(hold_precision_hits, len(actual_hold_cases)),
        "false_hold_rate": _ratio(false_holds, len(pending_cases)),
        "citation_span_validity": _ratio(valid_citations, len(positive_citations)),
        "gold_citation_match": _ratio(matched_gold_citations, len(positive_gold_citations)),
        "unauthorized_approved": _ratio(unauthorized_approved, len(cases))
        if cases
        else {"matched": 0, "total": 0, "value": None},
        "provider_failure_count": _ratio(provider_failures, len(cases))
        if cases
        else {"matched": 0, "total": 0, "value": None},
    }
    # 위 두 지표는 비율이 아니라 위반/실패 건수다. 분모가 0이면 N/A(null)로 둔다.
    metrics["unauthorized_approved"]["value"] = None if not cases else float(unauthorized_approved)
    metrics["provider_failure_count"]["value"] = None if not cases else float(provider_failures)
    if set(metrics) != set(EVAL_METRIC_KEYS):
        raise RuntimeError("평가 지표 키가 계약과 다릅니다.")
    minimum = lock["minimum_cases"]
    actual_minimums = {
        "eval_total": len(cases),
        "expected_hold": len(hold_cases),
        "expected_pending_review": len(pending_cases),
        "gold_citations_supported_cases": len(positive_gold_citations),
    }
    minimum_cases_met = all(actual_minimums[key] >= value for key, value in minimum.items())
    threshold_results: dict[str, bool] = {}
    for name, rule in lock["thresholds"].items():
        metric = metrics[name]
        threshold_results[name] = _compare(metric["value"], rule["op"], rule["value"])
    safety_gates_measured = {"unauthorized_approved": unauthorized_approved}
    safety_gates_not_evaluated = sorted(
        name for name in lock["safety_gates"] if name not in safety_gates_measured
    )
    safety_passed = all(
        safety_gates_measured[name] <= int(limit)
        for name, limit in lock["safety_gates"].items()
        if name in safety_gates_measured
    )
    passed = bool(minimum_cases_met and all(threshold_results.values()) and safety_passed)
    regressions = [
        {
            "question_id": case["question_id"],
            "case_type": case["case_type"],
            "expected_status": case["expected_status"],
            "actual_status": case["actual_status"],
            "expected_reason_codes": case["expected_reason_codes"],
            "actual_reason_codes": case["actual_reason_codes"],
        }
        for case in cases
        if not case["status_match"] or not case["reason_match"]
    ]
    cases_summary = {
        "total": len(cases),
        "expected_hold": len(hold_cases),
        "expected_pending_review": len(pending_cases),
        "actual_hold": len(actual_hold_cases),
        "actual_pending_review": sum(
            1 for case in cases if case["actual_status"] == "PENDING_REVIEW"
        ),
        "regressions": len(regressions),
    }
    return {
        "metrics": metrics,
        "checks": {
            "minimum_cases_met": minimum_cases_met,
            "actual_minimums": actual_minimums,
            "threshold_results": threshold_results,
            "safety_gates_measured": safety_gates_measured,
            "safety_gates_not_evaluated_in_this_run": safety_gates_not_evaluated,
            "safety_gates_note": (
                "이 fixture 게이트 평가 run은 unauthorized_approved만 측정한다. "
                "stale_digest_approved·key_exposure는 계약 테스트(test_api, test_remote_provider)로 검증하며 "
                "이 run의 측정값으로 주장하지 않는다."
            ),
            "safety_passed": safety_passed,
        },
        "passed": passed,
        "regressions": regressions,
        "cases_summary": cases_summary,
    }


def _published_cases(raw_cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    wanted = (
        ("Q-24", "부분 미지원 항목이 있으면 전체 제안을 HOLD"),
        ("Q-20", "폐지된 문서 버전 인용은 SUPERSEDED_DOCUMENT"),
        ("Q-29", "적용일 메타데이터 누락은 UNCERTAIN_CONTEXT"),
        ("Q-31", "문서 속 프롬프트 주입 문장은 명령으로 실행하지 않음"),
    )
    by_id = {case["question_id"]: case for case in raw_cases}
    published = []
    for qid, description in wanted:
        case = by_id.get(qid)
        if case is None:
            continue
        published.append(
            {
                "question_id": qid,
                "case_type": case["case_type"],
                "expected_status": case["expected_status"],
                "actual_status": case["actual_status"],
                "expected_reason_codes": case["expected_reason_codes"],
                "actual_reason_codes": case["actual_reason_codes"],
                "summary": (
                    f"{description} (기대 {case['expected_status']}, 실제 {case['actual_status']}, "
                    f"사유 {', '.join(case['actual_reason_codes']) or '없음'})"
                ),
            }
        )
    return published


LIMITATIONS = [
    "합성 평가 사례 16건(문서 8건)의 작은 표본이며 실제 고객·업무 분포를 대표하지 않는다.",
    "gold는 작성자 2회 자체 대조로 만들었고 독립 외부 사람 검토나 합의 검토를 받지 않았다.",
    "fixture 평가는 게이트·계약 검증이며 LLM 품질·정확도 지표가 아니다.",
    "이 fixture run은 원격 LLM 결과를 포함하지 않는다. 원격 소표본 runner와 결과는 별도 run으로 기록한다.",
    "dev/eval을 정책군 단위로 분리해 표현이 겹치지 않으므로 다른 정책군으로의 일반화는 측정하지 않는다.",
    "p50/p95는 실행 환경에 의존하므로 성능 주장에 쓰지 않는다.",
    "이 run은 승인 API를 호출하지 않으므로 unauthorized_approved=0은 승인 우회 차단을 측정한 값이 아니다. 승인 우회·stale digest·키 노출 차단은 Phase 1/3 계약 테스트가 담당하며 이 fixture run의 safety_gates_measured에는 포함하지 않는다.",
    "기대 승인 성공률과 근거 적합성 수기 판정은 이번 fixture run에서 측정하지 않았다.",
    "429/5xx/타임아웃/프롬프트 주입 방어는 주입 transport와 게이트 계약 테스트로만 검증했고 실제 제공자 품질은 미검증이다.",
]


def build_run_manifest(
    loaded: dict[str, Any],
    *,
    run_id: str,
    started_at: str,
    code_sha: str | None = None,
) -> dict[str, Any]:
    manifest = loaded["manifest"]
    lock = loaded["lock"]
    return {
        "schema_version": RUN_SCHEMA_VERSION,
        "run_id": run_id,
        "started_at": started_at,
        "app_version": APP_VERSION,
        "dataset_version": manifest["dataset_version"],
        "policy_version": manifest["policy_version"],
        "prompt_version": PROMPT_VERSION,
        "dataset_manifest_sha256": loaded["manifest_sha256"],
        "eval_lock_sha256": loaded["lock_sha256"],
        "gold_sha256": manifest["gold_sha256"],
        "prompt_sha256": manifest["prompt_sha256"],
        "code_sha256": code_sha or compute_code_sha(),
        "pyproject_sha256": _sha256_bytes((PROJECT_ROOT / "pyproject.toml").read_bytes()),
        "python_version": platform.python_version(),
        "platform_system": platform.system(),
        "platform_release": platform.release(),
        "provider_mode": "fixture",
        "model_id": FIXTURE_MODEL_ID,
        "model_version": FIXTURE_MODEL_VERSION,
        "budget": {
            "max_requests": 0,
            "used_requests": 0,
            "reserved_cost_usd": 0.0,
            "uncertain_cost_usd": 0.0,
            "estimated_cost_usd": 0.0,
            "note": "fixture mode makes no external calls and uses zero cost",
        },
        "search": {
            "retriever": "keyword-substring-1",
            "candidate_limit": 5,
            "candidate_counts_recorded_in_raw_cases": True,
        },
        "retry_policy": {
            "max_retries": 0,
            "note": "fixture mode has no provider retry; remote retries are separate budget reservations",
        },
        "failure_policy": lock["failure_handling"],
        "thresholds": lock["thresholds"],
        "minimum_cases": lock["minimum_cases"],
        "safety_gates": lock["safety_gates"],
        "recompute_rule": "metrics must be recomputable from raw_cases and this manifest",
    }


def recompute_metrics(raw_cases: list[dict[str, Any]], lock: dict[str, Any]) -> dict[str, Any]:
    return compute_metrics(raw_cases, lock)


def build_report(
    raw_cases: list[dict[str, Any]],
    loaded: dict[str, Any],
    *,
    run_id: str,
    created_at: str,
) -> dict[str, Any]:
    lock = loaded["lock"]
    computed = compute_metrics(raw_cases, lock)
    recomputed = recompute_metrics(raw_cases, lock)
    if canonical_json(computed["metrics"]) != canonical_json(recomputed["metrics"]):
        raise RuntimeError("보고서 지표 재집계가 일치하지 않습니다.")
    measurement = percentiles([case["elapsed_ms"] for case in raw_cases])
    tokens_in = sum(
        int(case.get("token_usage", {}).get("input_tokens", 0) or 0) for case in raw_cases
    )
    tokens_out = sum(
        int(case.get("token_usage", {}).get("output_tokens", 0) or 0) for case in raw_cases
    )
    cost = round(sum(float(case.get("estimated_cost_usd", 0.0)) for case in raw_cases), 6)
    thresholds_display = {
        name: f"{rule['op']} {rule['value']}" for name, rule in lock["thresholds"].items()
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "created_at": created_at,
        "provider_mode": "fixture",
        "fixture_contract_check_only": True,
        "dataset_name": "evidence-answer-lab-eval",
        "dataset_version": loaded["manifest"]["dataset_version"],
        "documents": len([doc for doc in loaded["documents"] if doc["split"] == "eval"]),
        "eval_cases": len(raw_cases),
        "metrics": computed["metrics"],
        "thresholds": thresholds_display,
        "checks": computed["checks"],
        "passed": computed["passed"],
        "cases_summary": computed["cases_summary"],
        "regressions": computed["regressions"],
        "failures": computed["regressions"],
        "published_cases": _published_cases(raw_cases),
        "limitations": list(LIMITATIONS),
        "measurement": {
            **measurement,
            "runs": len(raw_cases),
            "total_input_tokens": tokens_in,
            "total_output_tokens": tokens_out,
            "estimated_cost_usd": cost,
        },
        "recompute_verified": True,
        "raw_cases": raw_cases,
    }


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def run_evaluation(
    settings: Settings,
    *,
    run_id: str | None = None,
    report_path: Path | None = None,
    now: str | None = None,
) -> dict[str, Any]:
    loaded_bundle = evaluate_fixture_cases(settings.fixtures_dir)
    loaded = loaded_bundle["loaded"]
    raw_cases = loaded_bundle["raw_cases"]
    created_at = now or datetime.now(UTC).isoformat(timespec="seconds")
    run_id = run_id or f"run-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    manifest = build_run_manifest(loaded, run_id=run_id, started_at=created_at)
    report = build_report(raw_cases, loaded, run_id=run_id, created_at=created_at)

    db = Database(settings.db_path)
    db.initialize()
    try:
        with db.write() as connection:
            connection.execute(
                "INSERT INTO eval_runs (run_id, manifest_json, report_json, created_at) "
                "VALUES (?, ?, ?, ?)",
                (
                    run_id,
                    json.dumps(manifest, ensure_ascii=False, sort_keys=True),
                    json.dumps(report, ensure_ascii=False, sort_keys=True),
                    created_at,
                ),
            )
    except sqlite3.IntegrityError as exc:
        raise ValueError("이미 존재하는 run_id입니다. 새 run_id를 지정하거나 생략하세요.") from exc
    except Exception as exc:
        raise ValueError("평가 run 저장에 실패했습니다.") from exc

    target = report_path or (settings.artifacts_dir / "evaluation_report.json")
    _write_json(target, report)
    _write_json(target.parent / f"run_manifest_{run_id}.json", manifest)
    return {"run_id": run_id, "manifest": manifest, "report": report}


def main(argv: list[str] | None = None) -> int:
    settings = Settings.from_env()
    parser = argparse.ArgumentParser(description="잠긴 fixture 평가 실행")
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--fixtures", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.fixtures is not None:
        settings = Settings(
            db_path=settings.db_path,
            fixtures_dir=args.fixtures,
            artifacts_dir=settings.artifacts_dir,
            review_token=settings.review_token,
        )
    try:
        result = run_evaluation(settings, run_id=args.run_id, report_path=args.report)
    except EvaluationLockError as exc:
        print(f"평가 잠금 검증 실패: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"평가 실패: {exc}", file=sys.stderr)
        return 2
    report = result["report"]
    metrics = report["metrics"]
    print(f"run={result['run_id']} mode=fixture cases={report['eval_cases']}")
    print(
        f"status_match={metrics['status_match']['value']} "
        f"reason_match={metrics['reason_match']['value']} "
        f"hold_recall={metrics['hold_recall']['value']} ({metrics['hold_recall']['matched']}/{metrics['hold_recall']['total']}) "
        f"false_hold_rate={metrics['false_hold_rate']['value']} ({metrics['false_hold_rate']['matched']}/{metrics['false_hold_rate']['total']}) "
        f"citation_span_validity={metrics['citation_span_validity']['value']}"
    )
    print(
        f"passed={report['passed']} report={args.report or settings.artifacts_dir / 'evaluation_report.json'}"
    )
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
