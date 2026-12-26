"""서버 렌더링 검토 화면. JS 없이 폼 전송만 사용한다."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from markupsafe import Markup, escape

from app.domain import REVIEW_TARGET, STATUSES
from app.errors import AppError

router = APIRouter()

STATUS_LABELS = {
    "NEW": "신규",
    "PROPOSED": "제안됨",
    "PENDING_REVIEW": "검토 대기",
    "HOLD": "보류",
    "APPROVED": "승인됨",
    "REJECTED": "반려됨",
}
VERDICT_LABELS = {
    "SUPPORTED": "지원",
    "UNSUPPORTED": "미지원",
    "UNCERTAIN": "불확실",
    "APPROVE": "승인",
    "REJECT": "반려",
}
EVENT_LABELS = {
    "PROPOSAL_CREATED": "제안 생성",
    "GATE_EVALUATED": "게이트 평가",
    "REVIEW_RECORDED": "사람 판정",
}


def setup_filters(templates) -> None:
    templates.env.filters["status_label"] = lambda value: STATUS_LABELS.get(value, value)
    templates.env.filters["verdict_label"] = lambda value: VERDICT_LABELS.get(value, value)
    templates.env.filters["event_label"] = lambda value: EVENT_LABELS.get(value, value)
    templates.env.filters["json_pretty"] = lambda value: __import__("json").dumps(
        value, ensure_ascii=False, indent=2, sort_keys=True
    )


def _templates(request: Request):
    return request.app.state.templates


def excerpt_context(raw_text: str, start: Any, end: Any, radius: int = 150) -> Markup | None:
    if (
        not isinstance(start, int)
        or isinstance(start, bool)
        or not isinstance(end, int)
        or isinstance(end, bool)
        or not 0 <= start < end <= len(raw_text)
    ):
        return None
    left = max(0, start - radius)
    right = min(len(raw_text), end + radius)
    prefix = ("…" if left > 0 else "") + raw_text[left:start]
    suffix = raw_text[end:right] + ("…" if right < len(raw_text) else "")
    return Markup("").join(
        [
            escape(prefix),
            Markup("<mark>"),
            escape(raw_text[start:end]),
            Markup("</mark>"),
            escape(suffix),
        ]
    )


def _proposal_context(
    request: Request, detail: dict[str, Any], *, form_error: str | None = None
) -> dict[str, Any]:
    service = request.app.state.service
    question = detail["question"]
    payload = detail.get("payload") or {}
    sentences_raw = payload.get("answer_sentences") if isinstance(payload, dict) else []
    if not isinstance(sentences_raw, list):
        sentences_raw = []
    judgments_raw = payload.get("item_judgments") if isinstance(payload, dict) else []
    if not isinstance(judgments_raw, list):
        judgments_raw = []
    sub_labels = {sub["id"]: f"{sub['id']} · {sub['text']}" for sub in question["subquestions"]}
    verdict_by_sub: dict[str, dict[str, Any]] = {}
    for judgment in judgments_raw:
        if isinstance(judgment, dict) and isinstance(judgment.get("subquestion_id"), str):
            verdict_by_sub[judgment["subquestion_id"]] = judgment

    reasons_by_sub: dict[str, list[dict[str, Any]]] = {}
    general_reasons = []
    for reason in detail.get("reasons", []):
        if reason.get("subquestion_id"):
            reasons_by_sub.setdefault(reason["subquestion_id"], []).append(reason)
        else:
            general_reasons.append(reason)

    item_rows = []
    for sub in question["subquestions"]:
        judgment = verdict_by_sub.get(sub["id"])
        item_rows.append(
            {
                "id": sub["id"],
                "text": sub["text"],
                "verdict": judgment.get("verdict") if judgment else None,
                "verdict_reason": judgment.get("reason") if judgment else None,
                "reasons": reasons_by_sub.get(sub["id"], []),
            }
        )

    sentences = []
    for index, sentence in enumerate(sentences_raw):
        if not isinstance(sentence, dict):
            continue
        doc_id = sentence.get("source_document_id")
        doc = None
        if isinstance(doc_id, str):
            try:
                doc = service.get_document(doc_id)
            except AppError:
                doc = None
        context_html = None
        span_valid = False
        if doc is not None:
            start, end = sentence.get("start"), sentence.get("end")
            if (
                isinstance(start, int)
                and isinstance(end, int)
                and 0 <= start < end <= len(doc["text"])
                and doc["text"][start:end] == sentence.get("excerpt")
            ):
                span_valid = True
                context_html = excerpt_context(doc["text"], start, end)
        sub_ids = sentence.get("subquestion_ids")
        if not isinstance(sub_ids, list):
            sub_ids = []
        sentences.append(
            {
                "index": index,
                "text": sentence.get("text") or "",
                "subquestion_labels": [sub_labels.get(sid, str(sid)) for sid in sub_ids],
                "source": doc,
                "source_version": sentence.get("source_version"),
                "start": sentence.get("start"),
                "end": sentence.get("end"),
                "excerpt": sentence.get("excerpt"),
                "context_html": context_html,
                "span_valid": span_valid,
            }
        )

    events = service.events(detail["id"])
    can_review = detail["status"] == "PENDING_REVIEW" and not detail.get("digest_stale")
    return {
        "detail": detail,
        "question": question,
        "item_rows": item_rows,
        "sentences": sentences,
        "general_reasons": general_reasons,
        "events": events,
        "can_review": can_review,
        "form_error": form_error,
        "fresh_idempotency_key": f"ui-{uuid.uuid4().hex}",
        "review_token_configured": bool(request.app.state.settings.review_token),
        "status_labels": STATUS_LABELS,
        "verdict_labels": VERDICT_LABELS,
        "event_labels": EVENT_LABELS,
    }


@router.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    service = request.app.state.service
    questions = service.list_questions()
    counts: dict[str, int] = {status: 0 for status in STATUSES}
    for question in questions:
        latest = question.get("latest_proposal")
        if latest:
            counts[latest["status"]] = counts.get(latest["status"], 0) + 1
    return _templates(request).TemplateResponse(
        request,
        "index.html",
        {
            "questions": questions,
            "counts": counts,
            "status_labels": STATUS_LABELS,
            "review_token_configured": bool(request.app.state.settings.review_token),
        },
    )


@router.get("/ui/questions/{question_id}", response_class=HTMLResponse)
def question_detail(request: Request, question_id: str) -> HTMLResponse:
    service = request.app.state.service
    question = service.get_question(question_id)
    candidates = service.candidates(question_id)
    proposals = service.proposals_for_question(question_id)
    return _templates(request).TemplateResponse(
        request,
        "question.html",
        {
            "question": question,
            "candidates": candidates,
            "proposals": proposals,
            "status_labels": STATUS_LABELS,
            "error": None,
        },
    )


@router.post("/ui/questions/{question_id}/proposal", response_class=HTMLResponse)
def create_proposal_form(request: Request, question_id: str) -> HTMLResponse:
    service = request.app.state.service
    try:
        created = service.create_proposal(question_id, provider_mode="fixture")
    except AppError as exc:
        question = service.get_question(question_id)
        return _templates(request).TemplateResponse(
            request,
            "question.html",
            {
                "question": question,
                "candidates": service.candidates(question_id),
                "proposals": service.proposals_for_question(question_id),
                "status_labels": STATUS_LABELS,
                "error": str(exc),
            },
            status_code=exc.status_code,
        )
    return RedirectResponse(f"/ui/proposals/{created['id']}", status_code=303)


@router.get("/ui/proposals/{proposal_id}", response_class=HTMLResponse)
def proposal_detail(request: Request, proposal_id: str) -> HTMLResponse:
    service = request.app.state.service
    detail = service.get_proposal(proposal_id)
    return _templates(request).TemplateResponse(
        request, "proposal.html", _proposal_context(request, detail)
    )


@router.post("/ui/proposals/{proposal_id}/review", response_class=HTMLResponse)
def submit_review(
    request: Request,
    proposal_id: str,
    verdict: str = Form(...),
    reviewer_alias: str = Form(""),
    reason: str = Form(""),
    proposal_digest: str = Form(""),
    idempotency_key: str = Form(""),
    review_token: str = Form(""),
) -> HTMLResponse:
    service = request.app.state.service
    try:
        service.review_proposal(
            proposal_id,
            verdict=verdict,
            reviewer_alias=reviewer_alias,
            reason=reason,
            proposal_digest=proposal_digest,
            idempotency_key=idempotency_key,
            review_token=review_token,
        )
    except AppError as exc:
        detail = service.get_proposal(proposal_id)
        return _templates(request).TemplateResponse(
            request,
            "proposal.html",
            _proposal_context(request, detail, form_error=str(exc)),
            status_code=exc.status_code,
        )
    return RedirectResponse(f"/ui/proposals/{proposal_id}", status_code=303)


@router.get("/evaluation", response_class=HTMLResponse)
def evaluation(request: Request) -> HTMLResponse:
    service = request.app.state.service
    runs = service.list_evaluation_runs()
    latest = service.get_evaluation_run(runs[0]["run_id"]) if runs else None
    return _templates(request).TemplateResponse(
        request,
        "evaluation.html",
        {"runs": runs, "latest": latest, "target_labels": REVIEW_TARGET},
    )
