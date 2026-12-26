from __future__ import annotations

import threading

import pytest

from app.errors import ConflictError

TOKEN = "test-review-token"


def _create(seeded_client, qid: str = "Q-01") -> dict:
    response = seeded_client.post(f"/questions/{qid}/proposals")
    assert response.status_code == 201
    return response.json()


def _review_kwargs(proposal: dict, verdict: str, key: str) -> dict:
    return {
        "verdict": verdict,
        "reviewer_alias": f"reviewer-{verdict.lower()}",
        "reason": "동시성/원자성 테스트 사유",
        "proposal_digest": proposal["digest"],
        "idempotency_key": key,
        "review_token": TOKEN,
    }


def test_audit_write_failure_rolls_back_review_and_status(seeded_client) -> None:
    proposal = _create(seeded_client)
    db = seeded_client.app.state.db
    service = seeded_client.app.state.service
    with db.write() as connection:
        connection.execute(
            """
            CREATE TRIGGER fail_review_audit
            BEFORE INSERT ON audit_events
            WHEN NEW.event_type = 'REVIEW_RECORDED'
            BEGIN
                SELECT RAISE(ABORT, 'audit write failed');
            END;
            """
        )
    try:
        with pytest.raises(Exception):
            service.review_proposal(
                proposal["id"], **_review_kwargs(proposal, "APPROVE", "atomic-1")
            )
    finally:
        with db.write() as connection:
            connection.execute("DROP TRIGGER fail_review_audit")
    detail = seeded_client.get(f"/proposals/{proposal['id']}").json()
    assert detail["status"] == "PENDING_REVIEW"
    assert detail["reviews"] == []
    events = seeded_client.get(f"/proposals/{proposal['id']}/events").json()["items"]
    assert [event["event_type"] for event in events] == ["PROPOSAL_CREATED", "GATE_EVALUATED"]


def test_concurrent_conflicting_reviews_only_one_wins(seeded_client) -> None:
    proposal = _create(seeded_client)
    service = seeded_client.app.state.service
    outcomes: list[str] = []
    lock = threading.Lock()
    barrier = threading.Barrier(2)

    def run(verdict: str, key: str) -> None:
        barrier.wait(timeout=5)
        try:
            service.review_proposal(
                proposal["id"], **_review_kwargs(proposal, verdict, key)
            )
            outcome = "ok"
        except ConflictError:
            outcome = "conflict"
        except Exception as exc:  # pragma: no cover - 실패 원인 노출
            outcome = f"error:{type(exc).__name__}:{exc}"
        with lock:
            outcomes.append(outcome)

    threads = [
        threading.Thread(target=run, args=("APPROVE", "concurrent-approve")),
        threading.Thread(target=run, args=("REJECT", "concurrent-reject")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)

    assert sorted(outcomes) == ["conflict", "ok"], outcomes
    detail = seeded_client.get(f"/proposals/{proposal['id']}").json()
    assert detail["status"] in {"APPROVED", "REJECTED"}
    assert len(detail["reviews"]) == 1
    events = seeded_client.get(f"/proposals/{proposal['id']}/events").json()["items"]
    assert [event["event_type"] for event in events].count("REVIEW_RECORDED") == 1


def test_concurrent_same_idempotency_key_same_body_is_replay(seeded_client) -> None:
    proposal = _create(seeded_client)
    service = seeded_client.app.state.service
    outcomes: list[tuple[bool, bool]] = []
    lock = threading.Lock()
    barrier = threading.Barrier(2)

    def run() -> None:
        barrier.wait(timeout=5)
        try:
            result = service.review_proposal(
                proposal["id"], **_review_kwargs(proposal, "APPROVE", "same-key-concurrent")
            )
            outcome = (True, bool(result["idempotent_replay"]))
        except Exception:
            outcome = (False, False)
        with lock:
            outcomes.append(outcome)

    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)

    assert all(ok for ok, _replay in outcomes), outcomes
    assert sorted(replay for _ok, replay in outcomes) in ([False, True], [False, False])
    detail = seeded_client.get(f"/proposals/{proposal['id']}").json()
    assert detail["status"] == "APPROVED"
    assert len(detail["reviews"]) == 1
    events = seeded_client.get(f"/proposals/{proposal['id']}/events").json()["items"]
    assert [event["event_type"] for event in events].count("REVIEW_RECORDED") == 1
