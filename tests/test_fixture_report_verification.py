import json
from pathlib import Path

import pytest

from app.config import Settings
from app.evaluate import run_evaluation
from tools.verify_fixture_report import verify

ROOT = Path(__file__).resolve().parents[1]


def test_independent_fixture_verification_rejects_tampered_metric(tmp_path):
    run_id = "fixture-independent-check"
    report_path = tmp_path / "report.json"
    run_evaluation(
        Settings(
            db_path=tmp_path / "eval.db",
            fixtures_dir=ROOT / "fixtures",
            artifacts_dir=tmp_path,
        ),
        run_id=run_id,
        report_path=report_path,
    )
    manifest_path = tmp_path / f"run_manifest_{run_id}.json"
    result = verify(report_path, manifest_path)
    assert result["verified"] is True
    assert result["raw_case_count"] == 16

    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["metrics"]["hold_recall"]["matched"] = 0
    report_path.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(ValueError, match="독립 지표"):
        verify(report_path, manifest_path)


def test_independent_fixture_verification_rejects_mixed_runs(tmp_path):
    report_path = tmp_path / "report.json"
    run_evaluation(
        Settings(
            db_path=tmp_path / "eval.db", fixtures_dir=ROOT / "fixtures", artifacts_dir=tmp_path
        ),
        run_id="fixture-mixed-check",
        report_path=report_path,
    )
    manifest_path = tmp_path / "run_manifest_fixture-mixed-check.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["run_id"] = "different-run"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="run 결속"):
        verify(report_path, manifest_path)


def test_independent_fixture_verification_rejects_raw_gold_change(tmp_path):
    report_path = tmp_path / "report.json"
    run_evaluation(
        Settings(
            db_path=tmp_path / "eval.db", fixtures_dir=ROOT / "fixtures", artifacts_dir=tmp_path
        ),
        run_id="fixture-gold-check",
        report_path=report_path,
    )
    manifest_path = tmp_path / "run_manifest_fixture-gold-check.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["raw_cases"][0]["expected_status"] = "HOLD"
    report_path.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(ValueError, match="잠긴 gold"):
        verify(report_path, manifest_path)
