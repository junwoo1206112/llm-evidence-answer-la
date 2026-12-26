"""FastAPI 앱 팩토리. 테스트는 Settings(...)로 격리한다."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import pages, routes
from app.config import Settings
from app.db import Database
from app.domain import APP_NAME, APP_VERSION
from app.errors import AppError
from app.services.review import ReviewService

logger = logging.getLogger(__name__)

CSP = (
    "default-src 'none'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "form-action 'self'; "
    "base-uri 'none'; "
    "frame-ancestors 'none'"
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "X-Robots-Tag": "noindex, nofollow",
}


class SameOriginMiddleware:
    """브라우저 상태 변경 요청의 교차 출처 폼 전송(CSRF)을 완화한다.

    Origin 헤더가 있으면 Host와 일치해야 한다. 단 no-referrer 브라우저 폼의
    Origin: null은 Sec-Fetch-Site: same-origin이 있을 때만 허용한다.
    로컬 토큰·별칭은 인증이 아니므로 교차 출처 요청을 먼저 차단한다.
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("method") in {"GET", "HEAD", "OPTIONS"}:
            await self.app(scope, receive, send)
            return
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        blocked = False
        site = headers.get(b"sec-fetch-site", b"").decode("latin-1").strip().lower()
        if site == "cross-site":
            blocked = True
        origin = headers.get(b"origin")
        if origin is not None:
            from urllib.parse import urlsplit

            if origin.strip().lower() == b"null":
                if site != "same-origin":
                    blocked = True
            else:
                host = headers.get(b"host", b"").decode("latin-1").strip().lower()
                try:
                    netloc = urlsplit(origin.decode("latin-1")).netloc.lower()
                except ValueError:
                    netloc = ""
                if not host or netloc != host:
                    blocked = True
        if blocked:
            body = json.dumps(
                {
                    "error": {
                        "code": "E_FORBIDDEN",
                        "message": "교차 출처 상태 변경 요청은 허용되지 않습니다.",
                    }
                },
                ensure_ascii=False,
            ).encode("utf-8")
            response_headers = [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(body)).encode("ascii")),
                *(
                    (key.encode("latin-1"), value.encode("latin-1"))
                    for key, value in SECURITY_HEADERS.items()
                ),
            ]
            await send({"type": "http.response.start", "status": 403, "headers": response_headers})
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)


class SecurityHeadersMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        async def wrapped_send(message):
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers", []))
                existing = {key.lower() for key, _ in headers}
                for key, value in SECURITY_HEADERS.items():
                    if key.lower().encode("latin-1") not in existing:
                        headers.append((key.encode("latin-1"), value.encode("latin-1")))
                if (
                    scope.get("path", "").startswith(
                        ("/ui", "/questions", "/proposals", "/documents")
                    )
                    and b"cache-control" not in existing
                ):
                    headers.append((b"cache-control", b"no-store"))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, wrapped_send)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.ensure_dirs()
    db = Database(settings.db_path)
    db.initialize()
    service = ReviewService(settings, db)

    templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
    pages.setup_filters(templates)

    app = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        docs_url=None,
        redoc_url=None,
        openapi_url="/openapi.json",
    )
    app.state.settings = settings
    app.state.db = db
    app.state.service = service
    app.state.templates = templates
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(SameOriginMiddleware)

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):
        return JSONResponse(status_code=exc.status_code, content=exc.to_body())

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "E_VALIDATION",
                    "message": "요청 형식이 올바르지 않습니다.",
                    "details": [
                        {"loc": list(error.get("loc", [])), "msg": error.get("msg", "")}
                        for error in exc.errors()
                    ],
                }
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException):
        codes = {404: "E_NOT_FOUND", 405: "E_METHOD_NOT_ALLOWED"}
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": codes.get(exc.status_code, "E_INTERNAL"),
                    "message": str(exc.detail),
                }
            },
        )

    @app.exception_handler(Exception)
    async def internal_error_handler(request: Request, exc: Exception):
        logger.exception("unhandled error path=%s", request.url.path)
        return JSONResponse(
            status_code=500,
            headers=SECURITY_HEADERS,
            content={
                "error": {
                    "code": "E_INTERNAL",
                    "message": "서버 내부 오류가 발생했습니다. 잠시 후 다시 시도하세요.",
                }
            },
        )

    app.include_router(routes.router)
    app.include_router(pages.router)
    app.mount(
        "/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static"
    )
    return app
