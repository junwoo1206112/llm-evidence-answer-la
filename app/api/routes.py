"""JSON API 라우터."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from app.domain import APP_NAME, APP_VERSION
from app.errors import NotFoundError
from app.schemas import ProposalCreate, QuestionCreate, ReviewCreate

router = APIRouter()


@router.get("/health", response_model=None)
def health(request: Request) -> dict | JSONResponse:
    try:
        request.app.state.db.ping()
    except (sqlite3.Error, OSError):
        return JSONResponse(
            status_code=503,
            content={
                "status": "error",
                "database": "unavailable",
                "version": APP_VERSION,
                "name": APP_NAME,
            },
        )
    return {"status": "ok", "database": "ok", "version": APP_VERSION, "name": APP_NAME}


@router.get("/documents")
def list_documents(request: Request) -> dict:
    items = request.app.state.service.list_documents()
    return {"items": items, "total": len(items)}


@router.get("/documents/{document_id}")
def get_document(request: Request, document_id: str) -> dict:
    return request.app.state.service.get_document(document_id)


@router.get("/questions")
def list_questions(request: Request) -> dict:
    items = request.app.state.service.list_questions()
    return {"items": items, "total": len(items)}


@router.post("/questions", status_code=201)
def create_question(request: Request, payload: QuestionCreate) -> dict:
    return request.app.state.service.create_question(payload.model_dump())


@router.get("/questions/{question_id}")
def get_question(request: Request, question_id: str) -> dict:
    return request.app.state.service.get_question(question_id)


@router.get("/questions/{question_id}/candidates")
def get_candidates(request: Request, question_id: str) -> dict:
    items = request.app.state.service.candidates(question_id)
    return {"question_id": question_id, "items": items, "total": len(items)}


@router.post("/questions/{question_id}/proposals", status_code=201)
def create_proposal(
    request: Request,
    question_id: str,
    payload: ProposalCreate | None = None,
    x_review_token: str | None = Header(default=None, alias="X-Review-Token"),
) -> dict:
    provider_mode = payload.provider_mode if payload is not None else None
    return request.app.state.service.create_proposal(
        question_id, provider_mode=provider_mode, review_token=x_review_token
    )


@router.get("/proposals/{proposal_id}")
def get_proposal(request: Request, proposal_id: str) -> dict:
    return request.app.state.service.get_proposal(proposal_id)


@router.get("/proposals/{proposal_id}/events")
def get_events(request: Request, proposal_id: str) -> dict:
    return {"items": request.app.state.service.events(proposal_id)}


@router.post("/proposals/{proposal_id}/reviews")
def create_review(
    request: Request,
    proposal_id: str,
    payload: ReviewCreate,
    x_review_token: str | None = Header(default=None, alias="X-Review-Token"),
) -> dict:
    return request.app.state.service.review_proposal(
        proposal_id,
        verdict=payload.verdict,
        reviewer_alias=payload.reviewer_alias,
        reason=payload.reason,
        proposal_digest=payload.proposal_digest,
        idempotency_key=payload.idempotency_key,
        review_token=x_review_token,
    )


@router.get("/evaluation/runs/{run_id}")
def get_evaluation_run(request: Request, run_id: str) -> dict:
    run = request.app.state.service.get_evaluation_run(run_id)
    if run is None:
        raise NotFoundError("평가 run을 찾을 수 없습니다.")
    return run
