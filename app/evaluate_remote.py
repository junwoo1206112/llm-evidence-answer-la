"""명시적으로 선택한 잠긴 eval 사례만 실행하는 비용 제한 원격 평가."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import sqlite3
import sys
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import Settings
from app.evaluate import PROJECT_ROOT, compute_code_sha, load_locked_fixtures
from app.main import create_app
from app.services.providers.remote import RemoteProvider, Transport


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


_ENV_FILE_KEYS = frozenset(
    {
        "REVIEW_TOKEN",
        "ALLOW_REMOTE_LLM",
        "REMOTE_LLM_API_KEY",
        "REMOTE_LLM_MODEL",
        "REMOTE_ALLOWED_MODELS",
        "REMOTE_API_BASE",
        "REMOTE_MAX_REQUESTS_PER_RUN",
        "REMOTE_MAX_TOKENS_PER_REQUEST",
        "REMOTE_MAX_INPUT_BYTES",
        "REMOTE_MAX_CONCURRENT_REQUESTS",
        "REMOTE_MAX_ESTIMATED_COST_USD",
        "REMOTE_TIMEOUT_SECONDS",
        "REMOTE_PRICE_INPUT_USD_PER_M",
        "REMOTE_PRICE_OUTPUT_USD_PER_M",
        "DATABASE_PATH",
        "ARTIFACTS_DIR",
    }
)


def load_local_env(path: Path) -> None:
    """명시적으로 지정한 로컬 설정 파일을 데이터로 읽는다. 셸 코드 실행 없음."""
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError("로컬 설정 파일에는 KEY=VALUE 형식만 허용합니다.")
        key, value = line.split("=", 1)
        key = key.strip()
        if key not in _ENV_FILE_KEYS:
            raise ValueError(f"허용되지 않은 로컬 설정 키입니다: {key}")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        os.environ[key] = value


def _verify_seeded_sources(service, locked: dict[str, Any], case_ids: list[str]) -> None:
    expected_docs = {doc["id"]: doc for doc in locked["documents"]}
    actual_ids = {doc["id"] for doc in service.list_documents()}
    if actual_ids != set(expected_docs):
        raise ValueError("DB 문서 집합이 잠긴 합성 자료와 다릅니다.")
    for doc_id, expected in expected_docs.items():
        actual = service.get_document(doc_id)
        fields = ("text", "version", "effective_date", "policy_key", "split")
        if any(actual[field] != expected[field] for field in fields):
            raise ValueError(f"DB 문서가 잠긴 합성 자료와 다릅니다: {doc_id}")
    expected_questions = {q["id"]: q for q in locked["questions"]}
    for case_id in case_ids:
        actual = service.get_question(case_id)
        expected = expected_questions[case_id]
        fields = ("text", "split")
        actual_subs = [{"id": sub["id"], "text": sub["text"]} for sub in actual["subquestions"]]
        if (
            any(actual[field] != expected[field] for field in fields)
            or actual_subs != expected["subquestions"]
        ):
            raise ValueError(f"DB 질문이 잠긴 합성 자료와 다릅니다: {case_id}")


def run_remote_sample(
    settings: Settings,
    *,
    run_id: str,
    case_ids: list[str],
    price_source_url: str,
    report_path: Path | None = None,
    transport: Transport | None = None,
) -> dict[str, Any]:
    if not re.fullmatch(r"remote-[A-Za-z0-9_-]{1,80}", run_id):
        raise ValueError("run_id는 remote- 접두사와 영문·숫자·_-만 허용합니다.")
    if not case_ids or len(case_ids) != len(set(case_ids)):
        raise ValueError("중복 없는 평가 사례 ID를 하나 이상 지정해야 합니다.")
    if not price_source_url.startswith("https://"):
        raise ValueError("가격 출처는 HTTPS URL로 기록해야 합니다.")
    if not settings.review_token:
        raise ValueError("원격 실행에는 로컬 REVIEW_TOKEN이 필요합니다.")
    if not settings.allow_remote_llm:
        raise ValueError("원격 실행을 명시적으로 활성화해야 합니다.")
    if len(case_ids) > settings.remote_max_requests:
        raise ValueError("선택 사례 수가 원격 요청 수 상한을 초과합니다.")

    locked = load_locked_fixtures(settings.fixtures_dir)
    eval_questions = {q["id"]: q for q in locked["questions"] if q["split"] == "eval"}
    if any(case_id not in eval_questions for case_id in case_ids):
        raise ValueError("잠긴 eval 질문 ID만 선택할 수 있습니다.")
    if len(case_ids) >= locked["lock"]["minimum_cases"]["eval_total"]:
        raise ValueError("이 runner는 최소 분모 미만의 원격 소표본 전용입니다.")
    gold = {case["question_id"]: case for case in locked["gold"]["cases"]}
    if any(case_id not in gold for case_id in case_ids):
        raise ValueError("선택한 질문의 잠긴 gold가 없습니다.")

    settings = replace(settings, remote_run_id=run_id)
    app = create_app(settings)
    service = app.state.service
    if service.remote_provider is None or service.budget_ledger is None:
        raise ValueError(service.remote_config_error or "원격 provider 구성이 올바르지 않습니다.")
    if transport is not None:
        service.remote_provider = RemoteProvider(
            settings, service.budget_ledger, transport=transport
        )
    target = report_path or settings.artifacts_dir / f"remote_report_{run_id}.json"
    manifest_target = target.parent / f"run_manifest_{run_id}.json"
    if target.exists() or manifest_target.exists():
        raise ValueError("동일 이름의 평가 산출물이 이미 있습니다. 새 run_id를 사용하세요.")
    with app.state.db.read() as connection:
        if connection.execute("SELECT 1 FROM eval_runs WHERE run_id = ?", (run_id,)).fetchone():
            raise ValueError("이미 존재하는 run_id입니다.")

    service.seed_fixtures()
    _verify_seeded_sources(service, locked, case_ids)
    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    raw_cases: list[dict[str, Any]] = []
    for case_id in case_ids:
        proposal = service.create_proposal(
            case_id, provider_mode="remote", review_token=settings.review_token
        )
        raw_cases.append(
            {
                "question_id": case_id,
                "proposal_id": proposal["id"],
                "expected_status": gold[case_id]["expected_status"],
                "actual_status": proposal["status"],
                "reason_codes": proposal["reason_codes"],
                "payload": proposal["payload"],
                "model_id": proposal["model_id"],
                "model_version": proposal["model_version"],
                "token_usage": proposal["token_usage"],
                "cost_accounting": proposal["cost_accounting"],
                "latency_ms": proposal["latency_ms"],
            }
        )
    budget = service.budget_ledger.snapshot(run_id)
    minimum = locked["lock"]["minimum_cases"]["eval_total"]
    manifest = {
        "run_id": run_id,
        "provider_mode": "remote",
        "selected_case_ids": case_ids,
        "dataset_version": locked["manifest"]["dataset_version"],
        "dataset_manifest_sha256": locked["manifest_sha256"],
        "eval_lock_sha256": locked["lock_sha256"],
        "prompt_sha256": locked["manifest"]["prompt_sha256"],
        "code_sha256": compute_code_sha(),
        "pyproject_sha256": _sha256(PROJECT_ROOT / "pyproject.toml"),
        "python_version": platform.python_version(),
        "platform_system": platform.system(),
        "model_id": settings.remote_model,
        "model_versions_observed": sorted({c["model_version"] for c in raw_cases}),
        "price_source_url": price_source_url,
        "price_input_usd_per_million": settings.remote_price_input_per_million_usd,
        "price_output_usd_per_million": settings.remote_price_output_per_million_usd,
        "max_requests": settings.remote_max_requests,
        "max_estimated_cost_usd": settings.remote_max_estimated_cost_usd,
        "max_input_bytes": settings.remote_max_input_bytes,
        "max_output_tokens": settings.remote_max_tokens_per_request,
        "max_concurrent_requests": settings.remote_max_concurrent_requests,
        "budget": budget,
        "started_at": started_at,
    }
    report = {
        "run_id": run_id,
        "provider_mode": "remote",
        "eval_cases": len(raw_cases),
        "minimum_eval_cases": minimum,
        "quality_gate_passed": None,
        "quality_gate_note": "소표본 원격 실행이며 잠긴 전체 평가의 품질 합격 판정이 아닙니다.",
        "status_counts": {
            status: sum(case["actual_status"] == status for case in raw_cases)
            for status in ("PENDING_REVIEW", "HOLD")
        },
        "provider_failure_count": sum(
            any(code.startswith("PROVIDER_") for code in case["reason_codes"]) for case in raw_cases
        ),
        "total_input_tokens": sum(c["token_usage"].get("input_tokens", 0) for c in raw_cases),
        "total_output_tokens": sum(c["token_usage"].get("output_tokens", 0) for c in raw_cases),
        "committed_cost_usd": (budget or {}).get("committed_cost_micros", 0) / 1_000_000,
        "uncertain_cost_usd": (budget or {}).get("uncertain_cost_micros", 0) / 1_000_000,
        "raw_cases": raw_cases,
    }
    with app.state.db.write() as connection:
        connection.execute(
            "INSERT INTO eval_runs (run_id, manifest_json, report_json, created_at) VALUES (?, ?, ?, ?)",
            (
                run_id,
                json.dumps(manifest, ensure_ascii=False, sort_keys=True),
                json.dumps(report, ensure_ascii=False, sort_keys=True),
                started_at,
            ),
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest_target.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {"manifest": manifest, "report": report, "report_path": str(target)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="명시적 비용 한도의 원격 소표본 평가")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--case-id", action="append", required=True)
    parser.add_argument("--price-source-url", required=True)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--env-file", type=Path, help="Git에서 제외한 로컬 KEY=VALUE 설정 파일")
    args = parser.parse_args(argv)
    try:
        if args.env_file is not None:
            load_local_env(args.env_file)
        result = run_remote_sample(
            Settings.from_env(),
            run_id=args.run_id,
            case_ids=args.case_id,
            price_source_url=args.price_source_url,
            report_path=args.report,
        )
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"원격 평가 준비/저장 실패: {exc}", file=sys.stderr)
        return 2
    print(
        f"run={args.run_id} mode=remote cases={result['report']['eval_cases']} "
        f"quality_gate=N/A report={result['report_path']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
