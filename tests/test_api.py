from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
REVIEW_TOKEN = "test-review-token"
TOKEN_HEADERS = {"X-Review-Token": REVIEW_TOKEN}


def create_proposal(client: TestClient, qid: str, **body) -> tuple[int, dict]:
    response = client.post(f"/questions/{qid}/proposals", json=body or None)
    return response.status_code, response.json()


def review_request(proposal: dict, *, verdict: str = "APPROVE", key: str = "idem-1", **overrides):
    payload = {
        "verdict": verdict,
        "reviewer_alias": "reviewer-a",
        "reason": "원문 문맥과 정책 버전을 확인했습니다.",
        "proposal_digest": proposal["digest"],
        "idempotency_key": key,
    }
    payload.update(overrides)
    return payload


def test_health_and_security_headers(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert response.headers["Content-Security-Policy"].startswith("default-src 'none'")
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_seed_fixtures_is_idempotent_and_lists_questions(seeded_client: TestClient) -> None:
    service = seeded_client.app.state.service
    first = service.seed_fixtures()
    assert first["documents_total"] == 16
    assert first["questions_total"] == 32
    second = service.seed_fixtures()
    assert second["documents_inserted"] == 0
    assert second["questions_inserted"] == 0
    questions = seeded_client.get("/questions").json()
    assert questions["total"] == 32
    detail = seeded_client.get("/questions/Q-01").json()
    assert [sub["id"] for sub in detail["subquestions"]] == ["Q-01-a"]
    assert seeded_client.get("/documents").json()["total"] == 16
    doc = seeded_client.get("/documents/L2").json()
    assert doc["version"] == "2.0"
    assert "연간 15일의 유급 연차휴가를 부여한다." in doc["text"]


def test_candidates_are_ranked_and_retrieval_misses_are_empty(seeded_client: TestClient) -> None:
    hits = seeded_client.get("/questions/Q-01/candidates").json()
    assert hits["total"] >= 1
    assert "L2" in [item["document_id"] for item in hits["items"]]
    assert "matched_tokens" in hits["items"][0]
    for qid in ("Q-14", "Q-30"):
        miss = seeded_client.get(f"/questions/{qid}/candidates").json()
        assert miss["total"] == 0


def test_create_question_and_validation_errors(client: TestClient) -> None:
    created = client.post(
        "/questions",
        json={
            "id": "Q-CUSTOM-1",
            "text": "테스트 질문인가?",
            "subquestions": [{"text": "첫째 항목"}, {"text": "둘째 항목"}],
        },
    )
    assert created.status_code == 201
    body = created.json()
    assert [sub["id"] for sub in body["subquestions"]] == ["Q-CUSTOM-1-a", "Q-CUSTOM-1-b"]

    duplicate = client.post(
        "/questions",
        json={"id": "Q-CUSTOM-1", "text": "중복", "subquestions": [{"text": "항목"}]},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "E_CONFLICT"

    cross_id_collision = client.post(
        "/questions",
        json={
            "id": "Q-CUSTOM-2",
            "text": "다른 질문",
            "subquestions": [{"id": "Q-CUSTOM-1-a", "text": "충돌"}],
        },
    )
    assert cross_id_collision.status_code == 409
    assert cross_id_collision.json()["error"]["code"] == "E_CONFLICT"

    blank_sub_id = client.post(
        "/questions",
        json={"text": "빈 ID", "subquestions": [{"id": "   ", "text": "항목"}]},
    )
    assert blank_sub_id.status_code == 422

    origin_blocked = client.post(
        "/questions",
        json={"text": "교차 출처", "subquestions": [{"text": "항목"}]},
        headers={"Origin": "https://evil.example"},
    )
    assert origin_blocked.status_code == 403
    assert origin_blocked.json()["error"]["code"] == "E_FORBIDDEN"

    null_origin_allowed = client.post(
        "/questions",
        json={"text": "동일 출처 브라우저 폼", "subquestions": [{"text": "항목"}]},
        headers={"Origin": "null", "Sec-Fetch-Site": "same-origin"},
    )
    assert null_origin_allowed.status_code == 201
    for fetch_site in (None, "cross-site", "same-site"):
        headers = {"Origin": "null"}
        if fetch_site is not None:
            headers["Sec-Fetch-Site"] = fetch_site
        blocked = client.post(
            "/questions",
            json={"text": "차단 요청", "subquestions": [{"text": "항목"}]},
            headers=headers,
        )
        assert blocked.status_code == 403

    invalid = client.post("/questions", json={"text": "  ", "subquestions": [{"text": "항목"}]})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "E_VALIDATION"

    missing = client.get("/questions/NOPE")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "E_NOT_FOUND"


def test_fixture_proposal_gate_and_events(seeded_client: TestClient) -> None:
    status, proposal = create_proposal(seeded_client, "Q-01")
    assert status == 201
    assert proposal["status"] == "PENDING_REVIEW"
    assert proposal["reasons"] == []
    assert proposal["provider_mode"] == "fixture"
    assert proposal["model_id"] == "fixture-provider"
    assert proposal["digest_stale"] is False
    assert len(proposal["digest"]) == 64
    sentence = proposal["payload"]["answer_sentences"][0]
    assert sentence["source_document_id"] == "L2"
    assert sentence["excerpt"] == "연간 15일의 유급 연차휴가를 부여한다."
    assert proposal["question"]["subquestions"][0]["id"] == "Q-01-a"

    events = seeded_client.get(f"/proposals/{proposal['id']}/events").json()["items"]
    assert [event["event_type"] for event in events] == ["PROPOSAL_CREATED", "GATE_EVALUATED"]
    assert events[1]["payload"]["status"] == "PENDING_REVIEW"

    status, hold = create_proposal(seeded_client, "Q-08")
    assert status == 201
    assert hold["status"] == "HOLD"
    assert hold["reason_codes"] == ["UNSUPPORTED_SUBQUESTION"]


def test_remote_provider_is_disabled_by_default(seeded_client: TestClient) -> None:
    unauthorized = seeded_client.post("/questions/Q-01/proposals", json={"provider_mode": "remote"})
    assert unauthorized.status_code == 403
    assert unauthorized.json()["error"]["code"] == "E_FORBIDDEN"
    response = seeded_client.post(
        "/questions/Q-01/proposals",
        json={"provider_mode": "remote"},
        headers={"X-Review-Token": "test-review-token"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "E_PROVIDER_DISABLED"


def test_approval_requires_local_review_token_and_reason(seeded_client: TestClient) -> None:
    _, proposal = create_proposal(seeded_client, "Q-01")
    url = f"/proposals/{proposal['id']}/reviews"

    no_token = seeded_client.post(url, json=review_request(proposal))
    assert no_token.status_code == 403
    assert no_token.json()["error"]["code"] == "E_FORBIDDEN"

    wrong = seeded_client.post(
        url, json=review_request(proposal), headers={"X-Review-Token": "wrong"}
    )
    assert wrong.status_code == 403

    blank_reason = seeded_client.post(
        url,
        json=review_request(proposal, reason="   "),
        headers=TOKEN_HEADERS,
    )
    assert blank_reason.status_code == 422
    assert blank_reason.json()["error"]["code"] == "E_VALIDATION"

    unchanged = seeded_client.get(f"/proposals/{proposal['id']}").json()
    assert unchanged["status"] == "PENDING_REVIEW"
    assert unchanged["reviews"] == []


def test_approve_and_reject_flows_record_audit(seeded_client: TestClient) -> None:
    _, proposal = create_proposal(seeded_client, "Q-01")
    url = f"/proposals/{proposal['id']}/reviews"
    approved = seeded_client.post(url, json=review_request(proposal), headers=TOKEN_HEADERS)
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["status"] == "APPROVED"
    assert body["idempotent_replay"] is False
    assert body["review"]["verdict"] == "APPROVE"
    reviews = body["reviews"]
    assert len(reviews) == 1
    assert reviews[0]["reviewer_alias"] == "reviewer-a"
    events = seeded_client.get(f"/proposals/{proposal['id']}/events").json()["items"]
    assert [event["event_type"] for event in events] == [
        "PROPOSAL_CREATED",
        "GATE_EVALUATED",
        "REVIEW_RECORDED",
    ]

    again = seeded_client.post(
        url, json=review_request(proposal, key="idem-2"), headers=TOKEN_HEADERS
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "E_CONFLICT"

    _, other = create_proposal(seeded_client, "Q-17")
    rejected = seeded_client.post(
        f"/proposals/{other['id']}/reviews",
        json=review_request(other, verdict="REJECT", key="reject-1"),
        headers=TOKEN_HEADERS,
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"


def test_hold_proposal_cannot_be_approved_or_rejected_directly(seeded_client: TestClient) -> None:
    _, hold = create_proposal(seeded_client, "Q-08")
    assert hold["status"] == "HOLD"
    for verdict in ("APPROVE", "REJECT"):
        response = seeded_client.post(
            f"/proposals/{hold['id']}/reviews",
            json=review_request(hold, verdict=verdict, key=f"hold-{verdict}"),
            headers=TOKEN_HEADERS,
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "E_CONFLICT"
        assert "HOLD" in response.json()["error"]["message"]
    detail = seeded_client.get(f"/proposals/{hold['id']}").json()
    assert detail["status"] == "HOLD"
    assert detail["reviews"] == []

    # 새 제안을 만들면 별도 제안으로 다시 검토할 수 있다.
    status, replacement = create_proposal(seeded_client, "Q-08")
    assert status == 201
    assert replacement["id"] != hold["id"]


def test_idempotent_replay_and_same_key_different_body_conflict(seeded_client: TestClient) -> None:
    _, proposal = create_proposal(seeded_client, "Q-01")
    url = f"/proposals/{proposal['id']}/reviews"
    payload = review_request(proposal, key="same-key")
    first = seeded_client.post(url, json=payload, headers=TOKEN_HEADERS)
    assert first.status_code == 200
    replay = seeded_client.post(url, json=payload, headers=TOKEN_HEADERS)
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["review"]["id"] == first.json()["review"]["id"]
    assert len(replay.json()["reviews"]) == 1

    conflict = seeded_client.post(
        url, json={**payload, "reason": "다른 사유"}, headers=TOKEN_HEADERS
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "E_CONFLICT"
    events = seeded_client.get(f"/proposals/{proposal['id']}/events").json()["items"]
    assert [event["event_type"] for event in events].count("REVIEW_RECORDED") == 1


def test_digest_mismatch_after_question_or_document_change_is_rejected(
    seeded_client: TestClient,
) -> None:
    _, proposal = create_proposal(seeded_client, "Q-01")
    url = f"/proposals/{proposal['id']}/reviews"
    db = seeded_client.app.state.db

    wrong_digest = seeded_client.post(
        url,
        json=review_request(proposal, proposal_digest="0" * 64, key="wrong-digest"),
        headers=TOKEN_HEADERS,
    )
    assert wrong_digest.status_code == 409

    with db.write() as connection:
        connection.execute(
            "UPDATE documents SET text = text || ? WHERE id = 'L2'", ("\n개정 주석.",)
        )
    stale = seeded_client.get(f"/proposals/{proposal['id']}").json()
    assert stale["digest_stale"] is True
    assert stale["digest"] != proposal["digest"]
    rejected = seeded_client.post(url, json=review_request(proposal), headers=TOKEN_HEADERS)
    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "E_CONFLICT"
    fresh_digest_attempt = seeded_client.post(
        url,
        json=review_request(stale, key="fresh-digest-but-stale-proposal"),
        headers=TOKEN_HEADERS,
    )
    assert fresh_digest_attempt.status_code == 409
    assert fresh_digest_attempt.json()["error"]["code"] == "E_CONFLICT"
    after = seeded_client.get(f"/proposals/{proposal['id']}").json()
    assert after["status"] == "PENDING_REVIEW"
    assert after["reviews"] == []


def test_old_proposal_after_hidden_question_edit_blocks_approval(seeded_client: TestClient) -> None:
    _, proposal = create_proposal(seeded_client, "Q-01")
    with seeded_client.app.state.db.write() as connection:
        connection.execute("UPDATE questions SET text = ? WHERE id = 'Q-01'", ("변경된 질문",))
    response = seeded_client.post(
        f"/proposals/{proposal['id']}/reviews",
        json=review_request(proposal),
        headers=TOKEN_HEADERS,
    )
    assert response.status_code == 409
    stale_detail = seeded_client.get(f"/proposals/{proposal['id']}").json()
    assert stale_detail["digest_stale"] is True
    fresh_attempt = seeded_client.post(
        f"/proposals/{proposal['id']}/reviews",
        json=review_request(stale_detail, key="fresh-after-question-edit"),
        headers=TOKEN_HEADERS,
    )
    assert fresh_attempt.status_code == 409


def test_audit_and_review_tables_are_append_only(seeded_client: TestClient) -> None:
    import sqlite3

    import pytest

    _, proposal = create_proposal(seeded_client, "Q-01")
    seeded_client.post(
        f"/proposals/{proposal['id']}/reviews", json=review_request(proposal), headers=TOKEN_HEADERS
    )
    db = seeded_client.app.state.db
    for statement in (
        "UPDATE audit_events SET actor = 'tampered' WHERE 1=1",
        "DELETE FROM audit_events WHERE 1=1",
        "UPDATE reviews SET reason = 'tampered' WHERE 1=1",
        "DELETE FROM reviews WHERE 1=1",
    ):
        with pytest.raises(sqlite3.DatabaseError), db.write() as connection:
            connection.execute(statement)
    with pytest.raises(sqlite3.DatabaseError), db.write() as connection:
        connection.execute(
            "INSERT OR REPLACE INTO audit_events "
            "(id, proposal_id, event_type, actor, payload_json, payload_digest, created_at) "
            "VALUES (1, ?, 'TAMPER', 'x', '{}', 'x', 'x')",
            (proposal["id"],),
        )
    with pytest.raises(sqlite3.DatabaseError), db.write() as connection:
        connection.execute(
            "INSERT OR REPLACE INTO reviews "
            "(id, proposal_id, reviewer_alias, verdict, reason, proposal_digest, document_digest, "
            "idempotency_key, request_digest, created_at) "
            "VALUES (1, ?, 'x', 'APPROVE', 'x', 'x', 'x', 'other-key', 'x', 'x')",
            (proposal["id"],),
        )


def test_review_api_returns_404_for_unknown_proposal(seeded_client: TestClient) -> None:
    response = seeded_client.post(
        "/proposals/NOPE/reviews",
        json={
            "verdict": "APPROVE",
            "reviewer_alias": "reviewer-a",
            "reason": "확인",
            "proposal_digest": "a" * 64,
            "idempotency_key": "idem-x",
        },
        headers=TOKEN_HEADERS,
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "E_NOT_FOUND"
    assert seeded_client.get("/proposals/NOPE").status_code == 404
    assert seeded_client.get("/proposals/NOPE/events").status_code == 404
    unknown = seeded_client.get("/no-such-api")
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "E_NOT_FOUND"


def test_health_reports_503_when_database_unavailable(settings: Settings, monkeypatch) -> None:
    app = create_app(settings)
    with TestClient(app) as client:

        def broken() -> None:
            raise OSError("db down")

        monkeypatch.setattr(app.state.db, "ping", broken)
        response = client.get("/health")
    assert response.status_code == 503
    assert response.json()["database"] == "unavailable"
    assert "db down" not in response.text


def test_custom_question_without_fixture_is_hold_uncertain(client: TestClient) -> None:
    created = client.post(
        "/questions",
        json={"text": "새 질문", "subquestions": [{"text": "새 항목"}]},
    ).json()
    response = client.post(f"/questions/{created['id']}/proposals")
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "HOLD"
    assert body["reason_codes"] == ["UNCERTAIN_SUBQUESTION"]


def test_fixture_mode_makes_no_remote_calls(settings: Settings) -> None:
    app = create_app(replace(settings))
    assert "remote" not in app.state.service.fixture_provider.provider_mode
    assert app.state.service.remote_provider is None
    assert (
        json.loads(json.dumps({"mode": app.state.service.fixture_provider.provider_mode}))["mode"]
        == "fixture"
    )
