"""Fixture 보고서를 평가 코드와 별개로 원시 사례에서 검산한다."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def code_sha256(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted((root / "app").rglob("*.py")):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def metric(matched: int, total: int, *, count: bool = False) -> dict[str, Any]:
    return {
        "matched": matched,
        "total": total,
        "value": None if total == 0 else float(matched) if count else round(matched / total, 3),
    }


def independent_metrics(cases: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    if len({case["question_id"] for case in cases}) != len(cases):
        raise ValueError("원시 사례 ID가 중복됩니다.")
    hold = [case for case in cases if case["expected_status"] == "HOLD"]
    pending = [case for case in cases if case["expected_status"] == "PENDING_REVIEW"]
    actual_hold = [case for case in cases if case["actual_status"] == "HOLD"]
    rows = [row for case in cases for row in case["item_rows"]]
    citations = [citation for case in pending for citation in case["citations"]]
    gold_citations = [citation for case in pending for citation in case["gold_citations"]]
    failures = sum(
        not case.get("provider_ok", True)
        or any(code.startswith("PROVIDER_") for code in case["actual_reason_codes"])
        for case in cases
    )
    for case in cases:
        if case["status_match"] != (case["expected_status"] == case["actual_status"]):
            raise ValueError(f"상태 일치 플래그 불일치: {case['question_id']}")
        if case["reason_match"] != (case["expected_reason_codes"] == case["actual_reason_codes"]):
            raise ValueError(f"사유 일치 플래그 불일치: {case['question_id']}")
        for row in case["item_rows"]:
            if row["match"] != (row["expected"] == row["actual"]):
                raise ValueError(f"항목 일치 플래그 불일치: {case['question_id']}")
    return {
        "status_match": metric(
            sum(c["expected_status"] == c["actual_status"] for c in cases), len(cases)
        ),
        "reason_match": metric(
            sum(c["expected_reason_codes"] == c["actual_reason_codes"] for c in cases), len(cases)
        ),
        "item_verdict_match": metric(sum(r["expected"] == r["actual"] for r in rows), len(rows)),
        "hold_recall": metric(sum(c["actual_status"] == "HOLD" for c in hold), len(hold)),
        "hold_precision": metric(
            sum(c["expected_status"] == "HOLD" for c in actual_hold), len(actual_hold)
        ),
        "false_hold_rate": metric(sum(c["actual_status"] == "HOLD" for c in pending), len(pending)),
        "citation_span_validity": metric(
            sum(c["valid"] is True for c in citations), len(citations)
        ),
        "gold_citation_match": metric(
            sum(c["matched"] is True for c in gold_citations), len(gold_citations)
        ),
        "unauthorized_approved": metric(
            sum(c["actual_status"] == "APPROVED" for c in cases), len(cases), count=True
        ),
        "provider_failure_count": metric(failures, len(cases), count=True),
    }


def verify_locked_cases(cases: list[dict[str, Any]], fixtures: Path) -> None:
    gold = {
        case["question_id"]: case
        for case in json.loads((fixtures / "gold.json").read_text(encoding="utf-8"))["cases"]
    }
    questions = {
        question["id"]: question
        for question in json.loads((fixtures / "questions.json").read_text(encoding="utf-8"))[
            "questions"
        ]
        if question["split"] == "eval"
    }
    documents = {
        doc["id"]: doc
        for doc in json.loads((fixtures / "documents.json").read_text(encoding="utf-8"))[
            "documents"
        ]
    }
    if {case["question_id"] for case in cases} != set(questions):
        raise ValueError("잠긴 평가 질문의 원시 사례가 누락되거나 추가됐습니다.")
    for case in cases:
        case_id = case["question_id"]
        expected = gold[case_id]
        if (
            case["expected_status"] != expected["expected_status"]
            or case["expected_reason_codes"] != sorted(expected["expected_reason_codes"])
            or case["case_type"] != expected["case_type"]
            or case["group"] != questions[case_id]["group"]
            or {row["subquestion_id"]: row["expected"] for row in case["item_rows"]}
            != expected["item_verdicts"]
        ):
            raise ValueError(f"잠긴 gold와 원시 사례가 다릅니다: {case_id}")
        gold_citations = case["gold_citations"]
        if len(gold_citations) != len(expected["expected_citations"]):
            raise ValueError(f"잠긴 gold 인용 수가 다릅니다: {case_id}")
        for row, locked in zip(gold_citations, expected["expected_citations"], strict=True):
            if any(row.get(key) != value for key, value in locked.items()):
                raise ValueError(f"잠긴 gold 인용이 다릅니다: {case_id}")
            matched = any(
                citation["document_id"] == locked["document_id"]
                and citation["version"] == locked["version"]
                and citation["start"] == locked["start"]
                and citation["end"] == locked["end"]
                and locked["subquestion_id"] in citation["subquestion_ids"]
                for citation in case["citations"]
            )
            if row["matched"] != matched:
                raise ValueError(f"gold 인용 일치 플래그가 다릅니다: {case_id}")
        for citation in case["citations"]:
            doc = documents.get(citation["document_id"])
            start, end = citation["start"], citation["end"]
            possible = (
                doc is not None
                and citation["version"] == doc["version"]
                and type(start) is int
                and type(end) is int
                and 0 <= start < end <= len(doc["text"])
            )
            if citation["valid"] and not possible:
                raise ValueError(f"유효하지 않은 인용을 유효로 표시했습니다: {case_id}")


def verify(report_path: Path, manifest_path: Path, *, root: Path = ROOT) -> dict[str, Any]:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    run_id = report["run_id"]
    if (
        manifest["run_id"] != run_id
        or report["provider_mode"] != "fixture"
        or manifest["provider_mode"] != "fixture"
        or report["fixture_contract_check_only"] is not True
    ):
        raise ValueError("보고서와 manifest의 fixture run 결속이 다릅니다.")
    fixtures = root / "fixtures"
    expected_hashes = {
        "code_sha256": code_sha256(root),
        "pyproject_sha256": sha256(root / "pyproject.toml"),
        "dataset_manifest_sha256": sha256(fixtures / "manifest.json"),
        "eval_lock_sha256": sha256(fixtures / "eval_lock.json"),
        "gold_sha256": sha256(fixtures / "gold.json"),
        "prompt_sha256": sha256(fixtures / "prompt_template.txt"),
    }
    for key, expected in expected_hashes.items():
        if manifest.get(key) != expected:
            raise ValueError(f"현재 작업 트리와 run 해시가 다릅니다: {key}")
    if (
        manifest.get("python_version") != platform.python_version()
        or manifest.get("platform_system") != platform.system()
        or manifest.get("platform_release") != platform.release()
    ):
        raise ValueError("현재 실행 환경이 manifest와 다릅니다.")
    if report["dataset_version"] != manifest["dataset_version"]:
        raise ValueError("자료 버전이 다릅니다.")
    cases = report["raw_cases"]
    if report["eval_cases"] != len(cases):
        raise ValueError("원시 사례 수가 다릅니다.")
    verify_locked_cases(cases, fixtures)
    metrics = independent_metrics(cases)
    if metrics != report["metrics"]:
        raise ValueError("원시 사례의 독립 지표 계산과 보고서가 다릅니다.")
    checks = report["checks"]
    minimum = manifest["minimum_cases"]
    observed = {
        "eval_total": len(cases),
        "expected_hold": sum(c["expected_status"] == "HOLD" for c in cases),
        "expected_pending_review": sum(c["expected_status"] == "PENDING_REVIEW" for c in cases),
        "gold_citations_supported_cases": metrics["gold_citation_match"]["total"],
    }
    if checks["actual_minimums"] != observed or checks["minimum_cases_met"] != all(
        observed[key] >= limit for key, limit in minimum.items()
    ):
        raise ValueError("최소 사례 판정이 다릅니다.")
    for key, rule in manifest["thresholds"].items():
        value = metrics[key]["value"]
        if rule["op"] == ">=":
            expected = value is not None and value >= rule["value"]
        elif rule["op"] == "<=":
            expected = value is not None and value <= rule["value"]
        elif rule["op"] == "==":
            expected = value is not None and value == rule["value"]
        else:
            raise ValueError(f"알 수 없는 문턱값 연산자: {rule['op']}")
        if checks["threshold_results"][key] != expected:
            raise ValueError(f"문턱값 판정이 다릅니다: {key}")
    safety = (
        metrics["unauthorized_approved"]["matched"]
        <= manifest["safety_gates"]["unauthorized_approved"]
    )
    passed = checks["minimum_cases_met"] and all(checks["threshold_results"].values()) and safety
    if checks["safety_passed"] != safety or report["passed"] != passed:
        raise ValueError("최종 합격 판정이 다릅니다.")
    return {
        "schema_version": "fixture-verification-1",
        "run_id": run_id,
        "provider_mode": "fixture",
        "verified": True,
        "report_path": str(report_path.resolve()),
        "report_sha256": sha256(report_path),
        "manifest_path": str(manifest_path.resolve()),
        "manifest_sha256": sha256(manifest_path),
        "raw_case_count": len(cases),
        "scope": "저장된 원시 사례·현재 코드/자료/환경과 보고서의 일치 검증; 원시 사례의 사실성이나 LLM 품질 검증 아님",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="fixture 보고서 독립 검산")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        result = verify(args.report, args.manifest)
        target = args.output or args.report.parent / f"verification_{result['run_id']}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(f"검산 실패: {exc}", file=sys.stderr)
        return 2
    print(f"verified=True run={result['run_id']} cases={result['raw_case_count']} output={target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
