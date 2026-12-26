from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.evaluate_remote import load_local_env, run_remote_sample
from app.main import create_app
from app.services.providers.remote import TransportResponse


def configured(settings: Settings) -> Settings:
    return replace(
        settings,
        allow_remote_llm=True,
        remote_api_key="synthetic-test-key",
        remote_model="gpt-4.1-mini",
        remote_max_requests=2,
        remote_max_tokens_per_request=1000,
        remote_max_input_bytes=32768,
        remote_max_concurrent_requests=1,
        remote_max_estimated_cost_usd=0.1,
        remote_price_input_per_million_usd=1.0,
        remote_price_output_per_million_usd=2.0,
    )


def test_remote_sample_separate_run_and_uncertain_cost(settings: Settings) -> None:
    calls = []

    def unavailable(*args):
        calls.append(args)
        return TransportResponse(status=500, body=b"{}", headers={})

    cfg = configured(settings)
    result = run_remote_sample(
        cfg,
        run_id="remote-sample-test",
        case_ids=["Q-17"],
        price_source_url="https://example.com/synthetic-prices",
        transport=unavailable,
    )
    assert len(calls) == 1
    assert result["manifest"]["provider_mode"] == "remote"
    assert result["manifest"]["selected_case_ids"] == ["Q-17"]
    assert result["report"]["quality_gate_passed"] is None
    assert result["report"]["provider_failure_count"] == 1
    assert result["report"]["uncertain_cost_usd"] > 0
    assert result["report"]["raw_cases"][0]["reason_codes"] == ["PROVIDER_UNAVAILABLE"]
    assert result["report"]["raw_cases"][0]["cost_accounting"]["status"] == "uncertain"
    assert "synthetic-test-key" not in json.dumps(result)
    stored = create_app(cfg).state.service.get_evaluation_run("remote-sample-test")
    assert stored is not None
    assert stored["manifest"]["provider_mode"] == "remote"
    assert result["report_path"].endswith("remote_report_remote-sample-test.json")


def test_remote_sample_records_success_without_fixture_merging(settings: Settings) -> None:
    fixture_path = Path(__file__).resolve().parents[1] / "fixtures" / "provider_proposals.json"
    proposal = json.loads(fixture_path.read_text(encoding="utf-8"))["proposals"]["Q-17"]
    response = {
        "model": "gpt-4.1-mini-synthetic-snapshot",
        "choices": [{"message": {"content": json.dumps(proposal, ensure_ascii=False)}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 50},
    }

    def transport(*_):
        return TransportResponse(status=200, body=json.dumps(response).encode("utf-8"), headers={})

    result = run_remote_sample(
        configured(settings),
        run_id="remote-success-test",
        case_ids=["Q-17"],
        price_source_url="https://example.com/synthetic-prices",
        transport=transport,
    )
    assert result["report"]["status_counts"]["PENDING_REVIEW"] == 1
    assert result["report"]["total_input_tokens"] == 100
    assert result["report"]["total_output_tokens"] == 50
    assert result["report"]["committed_cost_usd"] == 0.0002
    assert result["report"]["uncertain_cost_usd"] == 0
    assert result["report"]["quality_gate_passed"] is None
    assert result["manifest"]["model_versions_observed"] == ["gpt-4.1-mini-synthetic-snapshot"]
    with TestClient(create_app(configured(settings))) as client:
        page = client.get("/evaluation")
        assert page.status_code == 200
        assert "원격 소표본" in page.text
        assert "품질 관문: N/A" in page.text


def test_remote_sample_rejects_over_budget_selection_before_transport(settings: Settings) -> None:
    cfg = configured(settings)
    calls = []

    def transport(*args):
        calls.append(args)
        raise AssertionError("transport must not be called")

    with pytest.raises(ValueError, match="요청 수 상한"):
        run_remote_sample(
            cfg,
            run_id="remote-too-many",
            case_ids=["Q-17", "Q-18", "Q-19"],
            price_source_url="https://example.com/synthetic-prices",
            transport=transport,
        )
    assert calls == []


def test_remote_sample_rejects_dev_case_and_missing_opt_in(settings: Settings) -> None:
    cfg = configured(settings)
    with pytest.raises(ValueError, match="잠긴 eval"):
        run_remote_sample(
            cfg,
            run_id="remote-dev-case",
            case_ids=["Q-01"],
            price_source_url="https://example.com/synthetic-prices",
        )
    with pytest.raises(ValueError, match="활성화"):
        run_remote_sample(
            replace(cfg, allow_remote_llm=False),
            run_id="remote-disabled",
            case_ids=["Q-17"],
            price_source_url="https://example.com/synthetic-prices",
        )


def test_remote_sample_rejects_changed_seed_before_call(settings: Settings) -> None:
    cfg = configured(settings)
    app = create_app(cfg)
    app.state.service.seed_fixtures()
    with app.state.db.write() as connection:
        connection.execute("UPDATE questions SET text = '변경됨' WHERE id = 'Q-17'")
    calls = []

    def transport(*args):
        calls.append(args)
        raise AssertionError("transport must not be called")

    with pytest.raises(ValueError, match="DB 질문"):
        run_remote_sample(
            cfg,
            run_id="remote-changed-seed",
            case_ids=["Q-17"],
            price_source_url="https://example.com/synthetic-prices",
            transport=transport,
        )
    assert calls == []


def test_explicit_local_env_file_is_data_not_shell(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("REMOTE_LLM_API_KEY", "")
    monkeypatch.setenv("REMOTE_MAX_REQUESTS_PER_RUN", "")
    config = tmp_path / ".env"
    config.write_text(
        "# local only\nREMOTE_LLM_API_KEY='synthetic-key; echo unsafe'\nREMOTE_MAX_REQUESTS_PER_RUN=2\n",
        encoding="utf-8",
    )
    load_local_env(config)
    assert os.environ["REMOTE_LLM_API_KEY"] == "synthetic-key; echo unsafe"
    assert os.environ["REMOTE_MAX_REQUESTS_PER_RUN"] == "2"
    config.write_text("REMOTE_LLM_API_KEY=synthetic\nUNEXPECTED=1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="허용되지 않은"):
        load_local_env(config)
