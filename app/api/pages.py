"""서버 렌더링 화면. Phase 1에서는 최소 라우터만 두고 Phase 2에서 화면을 구현한다."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

router = APIRouter()


def setup_filters(templates) -> None:  # pragma: no cover - Phase 2에서 필터 추가
    return None


@router.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return HTMLResponse("<!doctype html><html lang=ko><body><h1>Evidence Answer Lab</h1></body></html>")
