from __future__ import annotations

import json
import threading
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.budget import BudgetExceeded, BudgetLedger
from app.services.providers.remote import RemoteProvider, TransportResponse

ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]
SECRET_KEY = "sk-test-secret-key-1234567890"
REMOTE_HEADERS = {"X-Review-Token": "test-review-token"}


def load_proposal_payload(qid: str = "Q-01") -> dict:
    data = json.loads((ROOT / "fixtures" / "provider_proposals.json").read_text(encoding="utf-8"))
    return data["proposals"][qid]


def remote_settings(settings: Settings, **overrides) -> Settings:
    base = replace(
        settings,
        allow_remote_llm=True,
        remote_api_key=SECRET_KEY,
        remote_model="gpt-4.1-mini",
        remote_max_requests=2,
        remote_max_tokens_per_request=1000,
        remote_max_input_bytes=32768,
        remote_max_concurrent_requests=2,
        remote_max_estimated_cost_usd=0.1,
        remote_timeout_seconds=5.0,
        remote_price_input_per_million_usd=1.0,
        remote_price_output_per_million_usd=2.0,
        remote_run_id="run-test",
    )
    return replace(base, **overrides)


def ok_response(
    payload: dict | None = None, *, prompt_tokens: int = 100, completion_tokens: int = 50
):
    content = payload if payload is not None else load_proposal_payload("Q-01")
    outer = {
        "model": "gpt-4.1-mini-2026-snapshot",
        "choices": [{"message": {"content": json.dumps(content, ensure_ascii=False)}}],
        "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
    }
    return TransportResponse(status=200, body=json.dumps(outer).encode("utf-8"), headers={})


def build_app(settings: Settings, transport, **overrides):
    remote = remote_settings(settings, **overrides)
    app = create_app(remote)
    calls: list[dict] = []

    def fake_transport(url, headers, body, timeout):
        calls.append({"url": url, "headers": headers, "body": body, "timeout": timeout})
        return transport(url, headers, body, timeout)

    ledger = BudgetLedger(app.state.db)
    provider = RemoteProvider(remote, ledger, transport=fake_transport)
    app.state.service.remote_provider = provider
    app.state.service.remote_config_error = None
    app.state.service.budget_ledger = ledger
    return app, calls, ledger, remote


def test_remote_disabled_without_full_settings(settings: Settings) -> None:
    response_app = create_app(settings)
    with TestClient(response_app) as client:
        client.app.state.service.seed_fixtures()
        disabled = client.post(
            "/questions/Q-01/proposals", json={"provider_mode": "remote"}, headers=REMOTE_HEADERS
        )
    assert disabled.status_code == 403
    assert disabled.json()["error"]["code"] == "E_PROVIDER_DISABLED"

    # ALLOW만 켜고 예산·모델이 없으면 여전히 거부한다.
    partial = replace(settings, allow_remote_llm=True, remote_api_key=SECRET_KEY)
    app = create_app(partial)
    with TestClient(app) as client:
        client.app.state.service.seed_fixtures()
        response = client.post(
            "/questions/Q-01/proposals", json={"provider_mode": "remote"}, headers=REMOTE_HEADERS
        )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "E_PROVIDER_DISABLED"


def test_disallowed_api_base_url_is_rejected(settings: Settings) -> None:
    app = create_app(remote_settings(settings, remote_api_base="https://evil.example/v1"))
    with TestClient(app) as client:
        client.app.state.service.seed_fixtures()
        response = client.post(
            "/questions/Q-01/proposals", json={"provider_mode": "remote"}, headers=REMOTE_HEADERS
        )
    assert response.status_code == 403
    assert "허용되지 않은" in response.json()["error"]["message"]


def test_remote_success_records_usage_cost_and_keeps_key_out_of_storage(settings: Settings) -> None:
    app, calls, ledger, _remote_settings = build_app(settings, lambda *_: ok_response())
    with TestClient(app) as client:
        client.app.state.service.seed_fixtures()
        unauthorized = client.post("/questions/Q-01/proposals", json={"provider_mode": "remote"})
        assert unauthorized.status_code == 403
        assert unauthorized.json()["error"]["code"] == "E_FORBIDDEN"
        assert calls == []
        response = client.post(
            "/questions/Q-01/proposals",
            json={"provider_mode": "remote"},
            headers=REMOTE_HEADERS,
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["status"] == "PENDING_REVIEW"
        assert body["provider_mode"] == "remote"
        assert body["model_id"] == "gpt-4.1-mini"
        assert body["model_version"] == "gpt-4.1-mini-2026-snapshot"
        assert body["token_usage"] == {"input_tokens": 100, "output_tokens": 50, "requests": 1}
        assert body["estimated_cost_usd"] == pytest.approx(0.0002)

        events = client.get(f"/proposals/{body['id']}/events").json()["items"]
        events_text = json.dumps(events, ensure_ascii=False)
        assert [event["event_type"] for event in events] == ["PROPOSAL_CREATED", "GATE_EVALUATED"]

        snapshot = ledger.snapshot("run-test")
        assert snapshot["used_requests"] == 1
        assert snapshot["committed_cost_micros"] == 200
        assert snapshot["reserved_requests"] == 0
        assert snapshot["reserved_cost_micros"] == 0
        assert snapshot["uncertain_requests"] == 0

        assert len(calls) == 1
        assert calls[0]["url"] == "https://api.openai.com/v1/chat/completions"
        assert calls[0]["headers"]["Authorization"] == f"Bearer {SECRET_KEY}"
        assert calls[0]["timeout"] == 5.0
        request_body = json.loads(calls[0]["body"].decode("utf-8"))
        user_content = json.loads(request_body["messages"][1]["content"])
        candidate_docs = user_content["candidate_documents"]
        assert any(
            doc["document_id"] == "L2" and "연간 15일의 유급 연차휴가를 부여한다." in doc["text"]
            for doc in candidate_docs
        )
        assert request_body["model"] == "gpt-4.1-mini"
        assert request_body["max_tokens"] == 1000
        # 키는 응답·감사·DB 어디에도 남지 않는다.
        with app.state.db.read() as connection:
            dump = "\n".join(connection.iterdump())
        assert SECRET_KEY not in response.text
        assert SECRET_KEY not in events_text
        assert SECRET_KEY not in dump
        assert SECRET_KEY not in json.dumps(snapshot)
        assert SECRET_KEY not in app.state.service.remote_provider._prompt_template()


@pytest.mark.parametrize(
    ("response", "expected_reason"),
    [
        (TransportResponse(status=429, body=b"{}", headers={}), "PROVIDER_RATE_LIMITED"),
        (TransportResponse(status=408, body=b"{}", headers={}), "PROVIDER_TIMEOUT"),
        (TransportResponse(status=500, body=b"{}", headers={}), "PROVIDER_UNAVAILABLE"),
        (
            TransportResponse(status=302, body=b"", headers={"location": "https://evil.example"}),
            "PROVIDER_UNAVAILABLE",
        ),
        (TransportResponse(status=200, body=b"not-json", headers={}), "PROVIDER_BAD_OUTPUT"),
        (TransportResponse(status=200, body=b"{}", headers={}), "PROVIDER_BAD_OUTPUT"),
        (TransportResponse(status=400, body=b"{}", headers={}), "PROVIDER_BAD_OUTPUT"),
    ],
)
def test_remote_failures_become_hold_with_reason_and_uncertain_cost(
    settings: Settings, response: TransportResponse, expected_reason: str
) -> None:
    app, calls, ledger, _remote = build_app(settings, lambda *_: response)
    with TestClient(app) as client:
        client.app.state.service.seed_fixtures()
        created = client.post(
            "/questions/Q-01/proposals", json={"provider_mode": "remote"}, headers=REMOTE_HEADERS
        )
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["status"] == "HOLD"
        assert body["reason_codes"] == [expected_reason]
        assert body["provider_mode"] == "remote"
        assert body["cost_accounting"]["status"] == "uncertain"
        assert body["cost_accounting"]["accounted_cost_usd"] > 0
        assert body["cost_accounting"]["budget_run_id"] == "run-test"
        assert body["estimated_cost_usd"] == body["cost_accounting"]["accounted_cost_usd"]
        page = client.get(f"/ui/proposals/{body['id']}")
        assert "청구 미확정" in page.text
        assert len(calls) == 1
        snapshot = ledger.snapshot("run-test")
        assert snapshot["uncertain_requests"] == 1
        assert snapshot["uncertain_cost_micros"] > 0
        assert snapshot["reserved_requests"] == 0
        assert snapshot["used_requests"] == 0
        assert SECRET_KEY not in created.text


def test_remote_timeout_becomes_hold_and_keeps_uncertain_cost(settings: Settings) -> None:
    app, calls, ledger, _remote = build_app(
        settings, lambda *_: (_ for _ in ()).throw(TimeoutError("slow"))
    )
    with TestClient(app) as client:
        client.app.state.service.seed_fixtures()
        created = client.post(
            "/questions/Q-01/proposals", json={"provider_mode": "remote"}, headers=REMOTE_HEADERS
        )
        assert created.status_code == 201
        assert created.json()["status"] == "HOLD"
        assert created.json()["reason_codes"] == ["PROVIDER_TIMEOUT"]
        assert len(calls) == 1
        snapshot = ledger.snapshot("run-test")
        assert snapshot["uncertain_requests"] == 1
        assert snapshot["uncertain_cost_micros"] > 0
        assert snapshot["reserved_cost_micros"] == 0


def test_remote_bad_output_empty_answer_is_hold(settings: Settings) -> None:
    valid_content = load_proposal_payload("Q-01")
    bad_responses = [
        TransportResponse(
            status=200,
            body=b'{"choices":[{"message":{"content":"{\\"answer_sentences\\":[],\\"item_judgments\\":[]}"}}]}',
            headers={},
        ),
    ]
    for usage in (
        None,
        {},
        {"prompt_tokens": -1, "completion_tokens": 2},
        {"completion_tokens": 2},
    ):
        outer: dict = {
            "model": "gpt-4.1-mini-2026-snapshot",
            "choices": [{"message": {"content": json.dumps(valid_content, ensure_ascii=False)}}],
        }
        if usage is not None:
            outer["usage"] = usage
        bad_responses.append(
            TransportResponse(status=200, body=json.dumps(outer).encode("utf-8"), headers={})
        )
    for index, bad in enumerate(bad_responses):
        run_id = f"run-bad-{index}"
        app, _calls, ledger, _remote = build_app(
            settings, lambda *_, bad=bad: bad, remote_run_id=run_id
        )
        with TestClient(app) as client:
            client.app.state.service.seed_fixtures()
            created = client.post(
                "/questions/Q-01/proposals",
                json={"provider_mode": "remote"},
                headers=REMOTE_HEADERS,
            )
            assert created.status_code == 201
            assert created.json()["status"] == "HOLD"
            assert created.json()["reason_codes"] == ["PROVIDER_BAD_OUTPUT"]
            assert ledger.snapshot(run_id)["uncertain_requests"] == 1


def test_remote_malformed_subquestion_type_becomes_gate_hold_not_500(
    settings: Settings,
) -> None:
    malformed = {
        "answer_sentences": [
            {
                "text": "연차 15일",
                "subquestion_ids": [{}],
                "source_document_id": "L2",
                "source_version": "2.0",
                "start": 0,
                "end": 1,
                "excerpt": "x",
            }
        ],
        "item_judgments": [{"subquestion_id": "Q-01-a", "verdict": "SUPPORTED", "reason": "r"}],
    }
    outer = {
        "model": "gpt-4.1-mini-2026-snapshot",
        "choices": [{"message": {"content": json.dumps(malformed, ensure_ascii=False)}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }
    response = TransportResponse(status=200, body=json.dumps(outer).encode("utf-8"), headers={})
    app, _calls, ledger, _remote = build_app(settings, lambda *_: response)
    with TestClient(app) as client:
        client.app.state.service.seed_fixtures()
        created = client.post(
            "/questions/Q-01/proposals",
            json={"provider_mode": "remote"},
            headers=REMOTE_HEADERS,
        )
        assert created.status_code == 201
        assert created.json()["status"] == "HOLD"
        assert "INVALID_SENTENCE" in created.json()["reason_codes"]
        snapshot = ledger.snapshot("run-test")
        assert snapshot["used_requests"] == 1
        assert snapshot["reserved_requests"] == 0


def test_remote_transport_exception_maps_to_unavailable_and_uncertain(settings: Settings) -> None:
    app, calls, ledger, _remote = build_app(
        settings, lambda *_: (_ for _ in ()).throw(OSError("connection refused"))
    )
    with TestClient(app) as client:
        client.app.state.service.seed_fixtures()
        created = client.post(
            "/questions/Q-01/proposals", json={"provider_mode": "remote"}, headers=REMOTE_HEADERS
        )
        assert created.status_code == 201
        assert created.json()["status"] == "HOLD"
        assert created.json()["reason_codes"] == ["PROVIDER_UNAVAILABLE"]
        assert len(calls) == 1
        snapshot = ledger.snapshot("run-test")
        assert snapshot["uncertain_requests"] == 1
        assert snapshot["uncertain_cost_micros"] > 0


def test_remote_output_still_passes_evidence_gate(settings: Settings) -> None:
    invalid = load_proposal_payload("Q-11")
    app, _calls, _ledger, _remote = build_app(settings, lambda *_: ok_response(invalid))
    with TestClient(app) as client:
        client.app.state.service.seed_fixtures()
        created = client.post(
            "/questions/Q-11/proposals", json={"provider_mode": "remote"}, headers=REMOTE_HEADERS
        )
        assert created.status_code == 201
        body = created.json()
        assert body["provider_mode"] == "remote"
        assert body["status"] == "HOLD"
        assert body["reason_codes"] == ["INVALID_SPAN"]


def test_remote_budget_exhaustion_prevents_second_external_call(settings: Settings) -> None:
    sequence = iter(
        [
            TransportResponse(status=500, body=b"{}", headers={}),
            ok_response(),
        ]
    )
    app, calls, ledger, _remote = build_app(
        settings, lambda *_: next(sequence), remote_max_requests=1
    )
    with TestClient(app) as client:
        client.app.state.service.seed_fixtures()
        first = client.post(
            "/questions/Q-01/proposals", json={"provider_mode": "remote"}, headers=REMOTE_HEADERS
        )
        assert first.status_code == 201
        assert first.json()["reason_codes"] == ["PROVIDER_UNAVAILABLE"]
        second = client.post(
            "/questions/Q-01/proposals", json={"provider_mode": "remote"}, headers=REMOTE_HEADERS
        )
        assert second.status_code == 201
        assert second.json()["status"] == "HOLD"
        assert second.json()["reason_codes"] == ["PROVIDER_BUDGET_EXCEEDED"]
        assert len(calls) == 1
        snapshot = ledger.snapshot("run-test")
        assert snapshot["uncertain_requests"] == 1
        assert snapshot["used_requests"] == 0


def test_budget_ledger_concurrent_reservation_allows_only_one(settings: Settings) -> None:
    app = create_app(settings)
    ledger = BudgetLedger(app.state.db)
    ledger.ensure_budget("concurrent-run", max_requests=1, max_cost_micros=10_000)
    barrier = threading.Barrier(8)
    outcomes: list[str] = []
    lock = threading.Lock()

    def worker() -> None:
        barrier.wait(timeout=5)
        try:
            ledger.reserve("concurrent-run", 1000)
            outcome = "reserved"
        except BudgetExceeded:
            outcome = "exceeded"
        with lock:
            outcomes.append(outcome)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert outcomes.count("reserved") == 1
    assert outcomes.count("exceeded") == 7
    snapshot = ledger.snapshot("concurrent-run")
    assert snapshot["reserved_requests"] == 1
    assert snapshot["reserved_cost_micros"] == 1000


def test_uncertain_cost_and_retry_are_reserved_separately(settings: Settings) -> None:
    app = create_app(settings)
    ledger = BudgetLedger(app.state.db)
    ledger.ensure_budget("retry-run", max_requests=2, max_cost_micros=4000)
    first = ledger.reserve("retry-run", 2000)
    ledger.settle(first, outcome="uncertain")
    snapshot = ledger.snapshot("retry-run")
    assert snapshot["uncertain_requests"] == 1
    assert snapshot["uncertain_cost_micros"] == 2000
    assert snapshot["reserved_cost_micros"] == 0
    assert snapshot["used_requests"] == 0

    second = ledger.reserve("retry-run", 2000)
    ledger.settle(second, outcome="committed", actual_cost_micros=500)
    snapshot = ledger.snapshot("retry-run")
    assert snapshot["used_requests"] == 1
    assert snapshot["committed_cost_micros"] == 500
    assert snapshot["uncertain_cost_micros"] == 2000
    with pytest.raises(BudgetExceeded):
        ledger.reserve("retry-run", 100)


def test_budget_ledger_rejects_commit_over_budget_and_keeps_uncertain(settings: Settings) -> None:
    app = create_app(settings)
    ledger = BudgetLedger(app.state.db)
    ledger.ensure_budget("cap-run", max_requests=2, max_cost_micros=1000)
    reservation = ledger.reserve("cap-run", 500)
    with pytest.raises(BudgetExceeded):
        ledger.settle(reservation, outcome="committed", actual_cost_micros=2000)
    snapshot = ledger.snapshot("cap-run")
    assert snapshot["committed_cost_micros"] == 0
    assert snapshot["used_requests"] == 0
    assert snapshot["reserved_requests"] == 0
    assert snapshot["reserved_cost_micros"] == 0
    assert snapshot["uncertain_requests"] == 1
    assert snapshot["uncertain_cost_micros"] == 2000


def test_uncertain_cost_blocks_when_cost_budget_would_be_exceeded(settings: Settings) -> None:
    app = create_app(settings)
    ledger = BudgetLedger(app.state.db)
    ledger.ensure_budget("cost-run", max_requests=10, max_cost_micros=3000)
    first = ledger.reserve("cost-run", 2000)
    ledger.settle(first, outcome="uncertain")
    with pytest.raises(BudgetExceeded):
        ledger.reserve("cost-run", 2000)


def test_concurrent_remote_requests_share_single_request_budget(settings: Settings) -> None:
    def slow_ok(url, headers, body, timeout):
        time.sleep(0.2)
        return ok_response()

    app, calls, ledger, _remote = build_app(settings, slow_ok, remote_max_requests=1)
    service = app.state.service
    service.seed_fixtures()
    barrier = threading.Barrier(2)
    statuses: list[str] = []
    lock = threading.Lock()

    def worker() -> None:
        barrier.wait(timeout=5)
        proposal = service.create_proposal(
            "Q-01", provider_mode="remote", review_token="test-review-token"
        )
        with lock:
            statuses.append(proposal["status"] + ":" + ",".join(proposal["reason_codes"]))

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)

    assert sorted(statuses) == sorted(["PENDING_REVIEW:", "HOLD:PROVIDER_BUDGET_EXCEEDED"])
    assert len(calls) == 1
    snapshot = ledger.snapshot("run-test")
    assert snapshot["used_requests"] == 1


def test_input_limit_holds_before_budget_and_transport(settings: Settings) -> None:
    app, calls, ledger, _remote = build_app(
        settings, lambda *_: ok_response(), remote_max_input_bytes=10
    )
    with TestClient(app) as client:
        client.app.state.service.seed_fixtures()
        response = client.post(
            "/questions/Q-01/proposals", json={"provider_mode": "remote"}, headers=REMOTE_HEADERS
        )
        assert response.status_code == 201
        body = response.json()
        assert body["reason_codes"] == ["PROVIDER_INPUT_LIMIT"]
        assert body["cost_accounting"]["status"] == "not_sent"
        assert body["cost_accounting"]["accounted_cost_usd"] == 0
        assert calls == []
        assert ledger.snapshot("run-test") is None


def test_actual_cost_over_budget_keeps_reported_uncertain_amount(settings: Settings) -> None:
    app, calls, ledger, _remote = build_app(
        settings, lambda *_: ok_response(prompt_tokens=200_000, completion_tokens=50)
    )
    with TestClient(app) as client:
        client.app.state.service.seed_fixtures()
        response = client.post(
            "/questions/Q-01/proposals", json={"provider_mode": "remote"}, headers=REMOTE_HEADERS
        )
        assert response.status_code == 201
        body = response.json()
        assert body["reason_codes"] == ["PROVIDER_BUDGET_EXCEEDED"]
        assert body["cost_accounting"]["status"] == "uncertain"
        assert body["cost_accounting"]["accounted_cost_usd"] == pytest.approx(0.2001)
        assert ledger.snapshot("run-test")["uncertain_cost_micros"] == 200_100
        assert len(calls) == 1


def test_concurrency_limit_holds_while_first_call_is_in_flight(settings: Settings) -> None:
    entered = threading.Event()
    release = threading.Event()

    def blocked_transport(*_):
        entered.set()
        assert release.wait(timeout=5)
        return ok_response()

    app, calls, ledger, _remote = build_app(
        settings,
        blocked_transport,
        remote_max_requests=3,
        remote_max_concurrent_requests=1,
    )
    service = app.state.service
    service.seed_fixtures()
    first_result: list[dict] = []

    def first_call() -> None:
        first_result.append(
            service.create_proposal(
                "Q-01", provider_mode="remote", review_token="test-review-token"
            )
        )

    thread = threading.Thread(target=first_call)
    thread.start()
    assert entered.wait(timeout=5)
    try:
        second = service.create_proposal(
            "Q-01", provider_mode="remote", review_token="test-review-token"
        )
        assert second["reason_codes"] == ["PROVIDER_CONCURRENCY_LIMIT"]
        assert second["cost_accounting"]["status"] == "not_sent"
        assert len(calls) == 1
        assert ledger.snapshot("run-test")["reserved_requests"] == 1
    finally:
        release.set()
        thread.join(timeout=10)
    assert len(first_result) == 1
    assert first_result[0]["status"] == "PENDING_REVIEW"
    assert ledger.snapshot("run-test")["reserved_requests"] == 0
