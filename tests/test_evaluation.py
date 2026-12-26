from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.evaluate import (
    EvaluationLockError,
    compute_metrics,
    evaluate_fixture_cases,
    load_locked_fixtures,
    run_evaluation,
)
from app.main import create_app
from app.services.providers.base import ProviderError

ROOT = Path(__file__).resolve().parents[1]


def eval_settings(settings: Settings, **overrides) -> Settings:
    return replace(
        settings,
        fixtures_dir=ROOT / "fixtures",
        artifacts_dir=settings.artifacts_dir / "eval-artifacts",
        **overrides,
    )


def run_once(settings: Settings, run_id: str = "run-test") -> dict:
    return run_evaluation(
        settings,
        run_id=run_id,
        report_path=settings.artifacts_dir / f"{run_id}.json",
        now="2026-12-26T00:00:00+00:00",
    )


def test_locked_fixture_evaluation_matches_contract_baseline(settings: Settings) -> None:
    result = run_once(eval_settings(settings))
    report = result["report"]
    metrics = report["metrics"]
    assert report["passed"] is True
    assert report["fixture_contract_check_only"] is True
    assert report["raw_cases"] is not None and len(report["raw_cases"]) == 16
    assert metrics["status_match"] == {"matched": 16, "total": 16, "value": 1.0}
    assert metrics["reason_match"] == {"matched": 16, "total": 16, "value": 1.0}
    assert metrics["item_verdict_match"] == {"matched": 23, "total": 24, "value": 0.958}
    assert metrics["hold_recall"] == {"matched": 9, "total": 9, "value": 1.0}
    assert metrics["hold_precision"] == {"matched": 9, "total": 9, "value": 1.0}
    assert metrics["false_hold_rate"] == {"matched": 0, "total": 7, "value": 0.0}
    assert metrics["citation_span_validity"] == {"matched": 11, "total": 11, "value": 1.0}
    assert metrics["gold_citation_match"] == {"matched": 11, "total": 11, "value": 1.0}
    assert metrics["unauthorized_approved"] == {"matched": 0, "total": 16, "value": 0.0}
    assert metrics["provider_failure_count"] == {"matched": 0, "total": 16, "value": 0.0}
    assert report["thresholds"]["status_match"] == ">= 1.0"
    assert report["checks"]["minimum_cases_met"] is True
    assert report["checks"]["safety_gates_measured"] == {"unauthorized_approved": 0}
    assert report["checks"]["safety_gates_not_evaluated_in_this_run"] == [
        "key_exposure",
        "stale_digest_approved",
    ]
    assert "계약 테스트" in report["checks"]["safety_gates_note"]
    assert all(report["checks"]["threshold_results"].values())
    assert report["regressions"] == []
    assert report["recompute_verified"] is True
    assert report["measurement"]["total_input_tokens"] == 0
    assert report["measurement"]["estimated_cost_usd"] == 0.0
    assert report["limitations"]
    published = {case["question_id"] for case in report["published_cases"]}
    assert {"Q-24", "Q-20", "Q-29", "Q-31"} <= published
    manifest = result["manifest"]
    assert manifest["provider_mode"] == "fixture"
    assert manifest["dataset_version"] == "evidence-answer-lab-2026-12-26.1"
    assert len(manifest["code_sha256"]) == 64
    assert len(manifest["dataset_manifest_sha256"]) == 64
    assert len(manifest["eval_lock_sha256"]) == 64
    assert len(manifest["prompt_sha256"]) == 64
    assert manifest["budget"]["used_requests"] == 0
    assert manifest["retry_policy"]["max_retries"] == 0
    assert manifest["search"]["candidate_counts_recorded_in_raw_cases"] is True
    assert manifest["failure_policy"]["zero_denominator"].startswith("report matched/total=0")


def test_report_metrics_are_recomputed_from_raw_cases(settings: Settings) -> None:
    ev = eval_settings(settings)
    result = run_once(ev)
    loaded = load_locked_fixtures(ROOT / "fixtures")
    recomputed = compute_metrics(result["report"]["raw_cases"], loaded["lock"])
    assert recomputed["metrics"] == result["report"]["metrics"]
    assert recomputed["regressions"] == result["report"]["regressions"]
    assert recomputed["passed"] is True


def test_failed_case_changes_metrics_and_fails_gate(settings: Settings) -> None:
    ev = eval_settings(settings)
    result = run_once(ev)
    raw_cases = json.loads(json.dumps(result["report"]["raw_cases"]))
    raw_cases[0]["actual_status"] = "HOLD"
    raw_cases[0]["status_match"] = False
    raw_cases[0]["actual_reason_codes"] = ["INVALID_SPAN"]
    raw_cases[0]["reason_match"] = False
    recomputed = compute_metrics(raw_cases, load_locked_fixtures(ROOT / "fixtures")["lock"])
    assert recomputed["passed"] is False
    assert recomputed["checks"]["threshold_results"]["status_match"] is False
    assert recomputed["metrics"]["status_match"]["matched"] == 15
    assert len(recomputed["regressions"]) == 1


def test_empty_or_small_sample_fails_and_zero_denominator_is_na(settings: Settings) -> None:
    loaded = load_locked_fixtures(ROOT / "fixtures")
    empty = compute_metrics([], loaded["lock"])
    assert empty["metrics"]["status_match"] == {"matched": 0, "total": 0, "value": None}
    assert empty["metrics"]["hold_recall"] == {"matched": 0, "total": 0, "value": None}
    assert empty["metrics"]["unauthorized_approved"]["value"] is None
    assert empty["metrics"]["provider_failure_count"]["value"] is None
    assert empty["checks"]["threshold_results"]["unauthorized_approved"] is False
    assert empty["checks"]["minimum_cases_met"] is False
    assert empty["passed"] is False

    result = run_once(eval_settings(settings))
    too_small = compute_metrics(result["report"]["raw_cases"][:5], loaded["lock"])
    assert too_small["checks"]["minimum_cases_met"] is False
    assert too_small["passed"] is False


def test_two_runs_are_deterministic_except_timing(settings: Settings) -> None:
    ev = eval_settings(settings)
    first = run_once(ev, "run-a")
    second = run_once(ev, "run-b")
    first_report = first["report"]
    second_report = second["report"]
    for key in ("metrics", "checks", "cases_summary", "regressions", "published_cases", "passed"):
        assert first_report[key] == second_report[key]
    first_raw = json.loads(json.dumps(first_report["raw_cases"]))
    second_raw = json.loads(json.dumps(second_report["raw_cases"]))
    for case in first_raw + second_raw:
        case.pop("elapsed_ms", None)
    assert first_raw == second_raw


def test_tampered_locked_dataset_is_refused(settings: Settings, tmp_path: Path) -> None:
    copied = tmp_path / "fixtures_copy"
    shutil.copytree(ROOT / "fixtures", copied)
    tampered = copied / "provider_proposals.json"
    data = json.loads(tampered.read_text(encoding="utf-8"))
    data["proposals"]["Q-17"]["item_judgments"][0]["verdict"] = "UNSUPPORTED"
    tampered.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    ev = replace(settings, fixtures_dir=copied, artifacts_dir=tmp_path / "artifacts-tampered")
    with pytest.raises(EvaluationLockError):
        run_once(ev, "run-tampered")


def test_weakened_lock_thresholds_are_refused(settings: Settings, tmp_path: Path) -> None:
    copied = tmp_path / "fixtures_lock_tamper"
    shutil.copytree(ROOT / "fixtures", copied)
    lock_path = copied / "eval_lock.json"
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    lock["thresholds"]["status_match"]["value"] = 0.5
    lock_path.write_text(json.dumps(lock, ensure_ascii=False, indent=2), encoding="utf-8")
    ev = replace(settings, fixtures_dir=copied, artifacts_dir=tmp_path / "artifacts-lock")
    with pytest.raises(EvaluationLockError, match="문턱값"):
        run_once(ev, "run-lock-tamper")


def test_provider_failure_is_recorded_as_explicit_hold_reason_and_fails_gate(
    settings: Settings,
) -> None:
    class FailingProvider:
        provider_mode = "fixture"

        def generate(self, question, candidates=None):
            raise ProviderError("timeout", "provider timed out")

    bundle = evaluate_fixture_cases(ROOT / "fixtures", provider=FailingProvider())
    raw_cases = bundle["raw_cases"]
    assert len(raw_cases) == 16
    assert all(case["provider_ok"] is False for case in raw_cases)
    assert all(case["actual_status"] == "HOLD" for case in raw_cases)
    assert all(case["actual_reason_codes"] == ["PROVIDER_TIMEOUT"] for case in raw_cases)
    computed = compute_metrics(raw_cases, bundle["loaded"]["lock"])
    assert computed["metrics"]["provider_failure_count"]["value"] == 16.0
    assert computed["metrics"]["false_hold_rate"] == {"matched": 7, "total": 7, "value": 1.0}
    assert computed["metrics"]["status_match"]["matched"] == 9
    assert computed["passed"] is False


def test_evaluation_run_api_and_page_expose_report(settings: Settings) -> None:
    ev = eval_settings(settings)
    run_once(ev, "run-api")
    app = create_app(ev)
    with TestClient(app) as client:
        response = client.get("/evaluation/runs/run-api")
        assert response.status_code == 200
        body = response.json()
        assert body["run_id"] == "run-api"
        assert body["manifest"]["provider_mode"] == "fixture"
        assert body["report"]["passed"] is True
        assert client.get("/evaluation/runs/missing").status_code == 404
        page = client.get("/evaluation")
        assert page.status_code == 200
        html = page.text
        assert "run-api" in html
        assert "PASS" in html
        assert "status_match" in html
        assert "fixture 계약 검증" in html
        assert "독립 외부 사람 검토" in html
        assert "Q-24" in html


def test_cli_writes_report_and_manifest_files(tmp_path: Path) -> None:
    report_path = tmp_path / "report.json"
    env = {
        **__import__("os").environ,
        "PYTHONIOENCODING": "utf-8",
        "DATABASE_PATH": str(tmp_path / "cli.db"),
        "ARTIFACTS_DIR": str(tmp_path / "artifacts"),
        "FIXTURES_DIR": str(ROOT / "fixtures"),
    }
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "app.evaluate",
            "--report",
            str(report_path),
            "--run-id",
            "cli-run",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert "run=cli-run mode=fixture cases=16" in result.stdout
    assert "status_match=1.0" in result.stdout
    assert "hold_recall=1.0 (9/9)" in result.stdout
    assert "passed=True" in result.stdout
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["run_id"] == "cli-run"
    assert report["passed"] is True
    assert (report_path.parent / "run_manifest_cli-run.json").is_file()
