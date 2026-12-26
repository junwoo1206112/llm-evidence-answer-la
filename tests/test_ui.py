from __future__ import annotations

from fastapi.testclient import TestClient

REVIEW_TOKEN = "test-review-token"


def create_proposal(client: TestClient, qid: str) -> dict:
    response = client.post(f"/questions/{qid}/proposals")
    assert response.status_code == 201, response.text
    return response.json()


def test_index_renders_questions_and_accessible_shell(seeded_client: TestClient) -> None:
    html = seeded_client.get("/").text
    assert "Evidence Answer Lab" in html
    assert "합성 데이터" in html
    assert "Q-01" in html and "Q-17" in html
    assert 'class="skip-link"' in html
    assert 'href="#main"' in html
    assert 'aria-label="주 메뉴"' in html
    assert 'scope="col"' in html
    assert '<caption class="sr-only">' in html
    assert "reviewer_alias" in html


def test_index_without_fixtures_shows_empty_state(client: TestClient) -> None:
    html = client.get("/").text
    assert "질문이 없습니다" in html
    assert "scripts/seed_demo.py" in html


def test_question_page_shows_candidates_and_creates_proposal(seeded_client: TestClient) -> None:
    page = seeded_client.get("/ui/questions/Q-01")
    assert page.status_code == 200
    html = page.text
    assert "현재 연차휴가 일수" in html
    assert "L2" in html and "연차휴가 규정 v2.0" in html
    assert "2026-01-01" in html
    assert "/ui/questions/Q-01/proposal" in html
    assert 'name="provider_mode" value="fixture"' in html
    assert "새 제안 생성" in html

    response = seeded_client.post("/ui/questions/Q-01/proposal", follow_redirects=False)
    assert response.status_code == 303
    location = response.headers["location"]
    assert location.startswith("/ui/proposals/P-")

    detail = seeded_client.get(location)
    assert detail.status_code == 200
    body = detail.text
    assert "검토 대기" in body
    assert "연간 15일의 유급 연차휴가가 부여됩니다." in body
    assert "연간 15일의 유급 연차휴가를 부여한다." in body
    assert "연차휴가 규정 v2.0" in body
    assert "<mark>연간 15일의 유급 연차휴가를 부여한다.</mark>" in body
    assert "제2조(연차 일수)" in body
    assert "span 일치" in body
    assert "지원" in body
    assert 'action="/ui/proposals/' in body
    assert 'name="proposal_digest"' in body
    assert 'name="idempotency_key"' in body
    assert 'name="review_token"' in body
    assert "reviewer_alias" in body and "신원 인증이 아닙니다" in body
    assert "제안 생성" in body and "게이트 평가" in body
    assert 'role="alert"' not in body


def test_hold_proposal_page_shows_item_reasons_and_no_review_form(
    seeded_client: TestClient,
) -> None:
    proposal = create_proposal(seeded_client, "Q-08")
    html = seeded_client.get(f"/ui/proposals/{proposal['id']}").text
    assert "보류" in html
    assert "UNSUPPORTED_SUBQUESTION" in html
    assert "무급 안식년 제도" in html
    assert "미지원" in html
    assert "HOLD 제안은 직접 승인하거나 반려할 수 없습니다" in html
    assert "fixture 모드는 같은 질문에 항상 같은 제안을 반환" in html
    assert f'action="/ui/proposals/{proposal["id"]}/review"' not in html
    assert "/ui/questions/Q-08" in html


def test_digest_mismatch_and_span_mismatch_are_visible(seeded_client: TestClient) -> None:
    invalid_span = create_proposal(seeded_client, "Q-11")
    span_html = seeded_client.get(f"/ui/proposals/{invalid_span['id']}").text
    assert "INVALID_SPAN" in span_html
    assert "span 불일치" in span_html

    proposal = create_proposal(seeded_client, "Q-01")
    with seeded_client.app.state.db.write() as connection:
        connection.execute("UPDATE documents SET text = text || '\n변경' WHERE id = 'L2'")
    stale_html = seeded_client.get(f"/ui/proposals/{proposal['id']}").text
    assert "현재 digest가 저장된 digest와 다릅니다" in stale_html
    assert (
        "저장된 게이트 결과는 통과였지만 현재 digest와 달라 그대로 승인할 수 없습니다" in stale_html
    )
    assert f'action="/ui/proposals/{proposal["id"]}/review"' not in stale_html


def test_ui_review_flow_requires_token_and_records_audit(seeded_client: TestClient) -> None:
    proposal = create_proposal(seeded_client, "Q-01")
    url = f"/ui/proposals/{proposal['id']}/review"
    form = {
        "verdict": "APPROVE",
        "reviewer_alias": "reviewer-a",
        "reason": "주변 문단과 정책 버전 대조 완료",
        "proposal_digest": proposal["digest"],
        "idempotency_key": "ui-test-1",
        "review_token": "wrong-token",
    }
    denied = seeded_client.post(url, data=form)
    assert denied.status_code == 403
    assert 'role="alert"' in denied.text
    assert "로컬 검토 권한이 없습니다" in denied.text
    korean_token = seeded_client.post(url, data={**form, "review_token": "한글토큰"})
    assert korean_token.status_code == 403
    assert 'role="alert"' in korean_token.text
    detail = seeded_client.get(f"/proposals/{proposal['id']}").json()
    assert detail["status"] == "PENDING_REVIEW"

    ok = seeded_client.post(
        url, data={**form, "review_token": REVIEW_TOKEN}, follow_redirects=False
    )
    assert ok.status_code == 303
    assert ok.headers["location"] == f"/ui/proposals/{proposal['id']}"
    page = seeded_client.get(ok.headers["location"]).text
    assert "승인됨" in page
    assert "주변 문단과 정책 버전 대조 완료" in page
    assert "사람 판정" in page
    assert 'action="/ui/proposals/' not in page
    assert "최종 판정이 완료되어 추가 판정은 허용되지 않습니다" in page
    events = seeded_client.get(f"/proposals/{proposal['id']}/events").json()["items"]
    assert [event["event_type"] for event in events] == [
        "PROPOSAL_CREATED",
        "GATE_EVALUATED",
        "REVIEW_RECORDED",
    ]


def test_ui_review_rejects_stale_digest_and_rerenders_fresh_digest(
    seeded_client: TestClient,
) -> None:
    proposal = create_proposal(seeded_client, "Q-01")
    with seeded_client.app.state.db.write() as connection:
        connection.execute("UPDATE questions SET text = ? WHERE id = 'Q-01'", ("바뀐 질문",))
    url = f"/ui/proposals/{proposal['id']}/review"
    response = seeded_client.post(
        url,
        data={
            "verdict": "APPROVE",
            "reviewer_alias": "reviewer-a",
            "reason": "오래된 화면",
            "proposal_digest": proposal["digest"],
            "idempotency_key": "ui-stale",
            "review_token": REVIEW_TOKEN,
        },
    )
    assert response.status_code == 409
    assert "이전 제안은 판정할 수 없으니" in response.text
    assert 'role="alert"' in response.text
    detail = seeded_client.get(f"/proposals/{proposal['id']}").json()
    assert detail["status"] == "PENDING_REVIEW"
    assert detail["reviews"] == []


def test_ui_review_error_preserves_non_secret_inputs(seeded_client: TestClient) -> None:
    proposal = create_proposal(seeded_client, "Q-01")
    response = seeded_client.post(
        f"/ui/proposals/{proposal['id']}/review",
        data={
            "verdict": "REJECT",
            "reviewer_alias": "reviewer-a",
            "reason": "주변 문맥 불일치",
            "proposal_digest": proposal["digest"],
            "idempotency_key": "ui-preserve",
            "review_token": "wrong-token",
        },
    )
    assert response.status_code == 403
    assert 'value="reviewer-a"' in response.text
    assert "주변 문맥 불일치</textarea>" in response.text
    assert 'value="REJECT" selected' in response.text
    assert "wrong-token" not in response.text


def test_question_text_is_escaped_in_pages(seeded_client: TestClient) -> None:
    created = seeded_client.post(
        "/questions",
        json={
            "id": "Q-XSS",
            "text": "<script>alert(1)</script> 질문",
            "subquestions": [{"text": "<b>항목</b>"}],
        },
    ).json()
    assert created["id"] == "Q-XSS"
    html = seeded_client.get("/ui/questions/Q-XSS").text
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "&lt;b&gt;항목&lt;/b&gt;" in html


def test_evaluation_page_without_runs(client: TestClient) -> None:
    html = client.get("/evaluation").text
    assert "아직 평가 run이 없습니다" in html
    assert "python -m app.evaluate" in html
