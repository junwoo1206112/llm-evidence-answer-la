"""제한적 원격 LLM provider 어댑터.

- 기본 off: ALLOW_REMOTE_LLM=true, API 키, 허용 모델, 요청 수·비용 예산이 모두 있어야 구성된다.
- 임의 base URL·리다이렉트·프록시를 허용하지 않는다. 기본 transport는 urllib + ProxyHandler({}) + no-redirect다.
- API 키는 요청 헤더에만 쓰고 로그·DB·응답·예외 메시지에 남기지 않는다.
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from math import ceil
from pathlib import Path
from typing import Any

from app.config import Settings
from app.services.budget import (
    BudgetExceeded,
    BudgetLedger,
    Reservation,
    estimate_request_cost_micros,
)
from app.services.providers.base import ProposalDraft, ProviderError

ALLOWED_REMOTE_BASE_URLS = frozenset({"https://api.openai.com/v1"})


@dataclass(frozen=True)
class TransportResponse:
    status: int
    body: bytes
    headers: dict[str, str]


Transport = Callable[[str, dict[str, str], bytes, float], TransportResponse]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def default_transport(
    url: str, headers: dict[str, str], body: bytes, timeout: float
) -> TransportResponse:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(request, timeout=timeout) as response:
            return TransportResponse(
                status=response.status,
                body=response.read(),
                headers={key.lower(): value for key, value in response.headers.items()},
            )
    except urllib.error.HTTPError as exc:
        return TransportResponse(
            status=exc.code,
            body=exc.read() if exc.fp is not None else b"",
            headers={key.lower(): value for key, value in (exc.headers or {}).items()},
        )
    except TimeoutError as exc:
        raise ProviderError("timeout", "원격 제공자 응답 시간이 초과되었습니다.") from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise ProviderError("timeout", "원격 제공자 응답 시간이 초과되었습니다.") from exc
        raise ProviderError("unavailable", "원격 제공자에 연결할 수 없습니다.") from exc


class RemoteProvider:
    provider_mode = "remote"

    def __init__(
        self,
        settings: Settings,
        ledger: BudgetLedger,
        *,
        transport: Transport | None = None,
    ) -> None:
        self.settings = settings
        self.ledger = ledger
        self.transport: Transport = transport or default_transport
        self._validate_settings()

    def _validate_settings(self) -> None:
        settings = self.settings
        if not settings.allow_remote_llm:
            raise ValueError("원격 LLM 모드가 비활성입니다(ALLOW_REMOTE_LLM=false).")
        if settings.remote_api_base not in ALLOWED_REMOTE_BASE_URLS:
            raise ValueError("허용되지 않은 원격 API base URL입니다.")
        if not settings.remote_api_key:
            raise ValueError("원격 API 키가 설정되지 않았습니다.")
        if not settings.remote_model or settings.remote_model not in settings.remote_allowed_models:
            raise ValueError("허용된 원격 모델이 설정되지 않았습니다.")
        if settings.remote_max_requests <= 0:
            raise ValueError("원격 요청 수 예산이 설정되지 않았습니다.")
        if settings.remote_max_tokens_per_request <= 0:
            raise ValueError("요청당 토큰 상한이 설정되지 않았습니다.")
        if settings.remote_max_input_bytes <= 0:
            raise ValueError("원격 입력 바이트 상한이 설정되지 않았습니다.")
        if settings.remote_max_concurrent_requests <= 0:
            raise ValueError("원격 동시 요청 상한이 설정되지 않았습니다.")
        if settings.remote_max_estimated_cost_usd <= 0:
            raise ValueError("원격 비용 예산이 설정되지 않았습니다.")
        if (
            settings.remote_price_input_per_million_usd <= 0
            or settings.remote_price_output_per_million_usd <= 0
        ):
            raise ValueError("원격 토큰 단가가 설정되지 않았습니다.")
        if settings.remote_timeout_seconds <= 0:
            raise ValueError("원격 타임아웃이 올바르지 않습니다.")

    @property
    def max_cost_micros(self) -> int:
        return int(round(self.settings.remote_max_estimated_cost_usd * 1_000_000))

    def _estimate_request_cost_micros(self, request_body: dict[str, Any]) -> int:
        input_bytes = self._input_bytes(request_body)
        return estimate_request_cost_micros(
            max_tokens_per_request=self.settings.remote_max_tokens_per_request,
            price_input_per_million_usd=self.settings.remote_price_input_per_million_usd,
            price_output_per_million_usd=self.settings.remote_price_output_per_million_usd,
            input_bytes=input_bytes,
        )

    @staticmethod
    def _input_bytes(request_body: dict[str, Any]) -> int:
        return sum(
            len(message["content"].encode("utf-8"))
            for message in request_body.get("messages", [])
            if isinstance(message, dict) and isinstance(message.get("content"), str)
        )

    def _prompt_template(self) -> str:
        return (Path(self.settings.fixtures_dir) / "prompt_template.txt").read_text(
            encoding="utf-8"
        )

    def _build_request(
        self, question: dict, candidates: list[dict], documents: dict[str, dict] | None = None
    ) -> dict[str, Any]:
        docs = []
        for candidate in candidates[:5]:
            full_doc = (documents or {}).get(candidate["document_id"])
            item = {
                "document_id": candidate["document_id"],
                "title": candidate["title"],
                "version": candidate["version"],
                "effective_date": candidate["effective_date"],
                "policy_key": candidate.get("policy_key"),
                "score": candidate["score"],
                "text": full_doc["text"] if full_doc else candidate.get("snippet", ""),
            }
            docs.append(item)
        user_payload = {
            "question": {
                "id": question["id"],
                "text": question["text"],
                "subquestions": [
                    {"id": sub["id"], "text": sub["text"]}
                    for sub in question.get("subquestions", [])
                ],
            },
            "candidate_documents": docs,
            "response_schema": {
                "answer_sentences": [
                    {
                        "text": "string",
                        "subquestion_ids": ["subquestion id"],
                        "source_document_id": "document id",
                        "source_version": "version",
                        "start": 0,
                        "end": 1,
                        "excerpt": "exact source text",
                    }
                ],
                "item_judgments": [
                    {
                        "subquestion_id": "subquestion id",
                        "verdict": "SUPPORTED|UNSUPPORTED|UNCERTAIN",
                        "reason": "string",
                    }
                ],
            },
        }
        return {
            "model": self.settings.remote_model,
            "messages": [
                {"role": "system", "content": self._prompt_template()},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            "max_tokens": self.settings.remote_max_tokens_per_request,
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }

    def generate(
        self,
        question: dict,
        candidates: list[dict] | None = None,
        *,
        budget_run_id: str = "default",
        documents: dict[str, dict] | None = None,
    ) -> ProposalDraft:
        candidates = candidates or []
        try:
            request_body = self._build_request(question, candidates, documents)
        except Exception as exc:  # noqa: BLE001 - 요청 준비 실패는 예약 전에 HOLD로 매핑
            raise ProviderError(
                "bad_output", "원격 요청을 준비하지 못했습니다(프롬프트·후보 문서 확인)."
            ) from exc
        if self._input_bytes(request_body) > self.settings.remote_max_input_bytes:
            raise ProviderError("input_limit", "원격 입력 바이트 상한을 초과했습니다.")
        self.ledger.ensure_budget(
            budget_run_id,
            max_requests=self.settings.remote_max_requests,
            max_cost_micros=self.max_cost_micros,
        )
        reservation_cost_micros = self._estimate_request_cost_micros(request_body)
        try:
            reservation = self.ledger.reserve(
                budget_run_id,
                reservation_cost_micros,
                max_concurrent_requests=self.settings.remote_max_concurrent_requests,
            )
        except BudgetExceeded as exc:
            raise ProviderError(exc.kind, str(exc)) from exc

        try:
            return self._complete_reserved(request_body, reservation)
        except ProviderError as exc:
            exc.cost_status = "uncertain"
            exc.accounted_cost_micros = exc.accounted_cost_micros or reservation.cost_micros
            exc.budget_run_id = budget_run_id
            raise
        except Exception as exc:  # noqa: BLE001 - 예약 이후 예상치 못한 오류도 청구 미확정
            self.ledger.settle(reservation, outcome="uncertain")
            error = ProviderError("unavailable", "원격 제공자 처리 중 오류가 발생했습니다.")
            error.cost_status = "uncertain"
            error.accounted_cost_micros = reservation.cost_micros
            error.budget_run_id = budget_run_id
            raise error from exc

    def _complete_reserved(
        self, request_body: dict[str, Any], reservation: Reservation
    ) -> ProposalDraft:

        url = f"{self.settings.remote_api_base.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.remote_api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        body = json.dumps(request_body, ensure_ascii=False).encode("utf-8")
        try:
            response = self.transport(url, headers, body, self.settings.remote_timeout_seconds)
        except ProviderError as exc:
            self.ledger.settle(reservation, outcome="uncertain")
            raise ProviderError(exc.kind, exc.message) from exc
        except TimeoutError as exc:
            self.ledger.settle(reservation, outcome="uncertain")
            raise ProviderError("timeout", "원격 제공자 응답 시간이 초과되었습니다.") from exc
        except Exception as exc:  # noqa: BLE001 - 외부 전송 실패는 HOLD로 매핑
            self.ledger.settle(reservation, outcome="uncertain")
            raise ProviderError("unavailable", "원격 제공자 호출에 실패했습니다.") from exc

        if 300 <= response.status < 400:
            self.ledger.settle(reservation, outcome="uncertain")
            raise ProviderError("unavailable", "원격 제공자 리다이렉트는 허용하지 않습니다.")
        if response.status == 429:
            self.ledger.settle(reservation, outcome="uncertain")
            raise ProviderError(
                "rate_limited", "원격 제공자가 요청 한도를 초과했다고 응답했습니다(429)."
            )
        if response.status == 408:
            self.ledger.settle(reservation, outcome="uncertain")
            raise ProviderError("timeout", "원격 제공자가 타임아웃을 반환했습니다(408).")
        if response.status >= 500:
            self.ledger.settle(reservation, outcome="uncertain")
            raise ProviderError("unavailable", f"원격 제공자 서버 오류({response.status})입니다.")
        if response.status < 200 or response.status >= 300:
            self.ledger.settle(reservation, outcome="uncertain")
            raise ProviderError(
                "bad_output", f"원격 제공자가 오류 응답을 반환했습니다({response.status})."
            )

        try:
            outer = json.loads(response.body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            self.ledger.settle(reservation, outcome="uncertain")
            raise ProviderError("bad_output", "원격 제공자 응답이 JSON이 아닙니다.") from exc
        content: Any = outer
        model_version = self.settings.remote_model
        if isinstance(outer, dict) and "choices" in outer:
            try:
                choice = outer["choices"][0]
                content = choice["message"]["content"]
                model_version = str(outer.get("model") or self.settings.remote_model)
            except (KeyError, IndexError, TypeError) as exc:
                self.ledger.settle(reservation, outcome="uncertain")
                raise ProviderError(
                    "bad_output", "원격 제공자 응답 구조가 예상과 다릅니다."
                ) from exc
            if isinstance(content, str):
                try:
                    content = json.loads(content)
                except ValueError as exc:
                    self.ledger.settle(reservation, outcome="uncertain")
                    raise ProviderError(
                        "bad_output", "원격 제공자 답변이 JSON 형식이 아닙니다."
                    ) from exc
        if not isinstance(content, dict):
            self.ledger.settle(reservation, outcome="uncertain")
            raise ProviderError("bad_output", "원격 제공자 답변이 객체가 아닙니다.")
        sentences = content.get("answer_sentences")
        judgments = content.get("item_judgments")
        if not isinstance(sentences, list) or not isinstance(judgments, list):
            self.ledger.settle(reservation, outcome="uncertain")
            raise ProviderError("bad_output", "원격 제공자 답변에 필수 구조가 없습니다.")
        if not sentences and not judgments:
            self.ledger.settle(reservation, outcome="uncertain")
            raise ProviderError("bad_output", "원격 제공자 답변이 비어 있습니다.")

        usage = outer.get("usage") if isinstance(outer, dict) else None
        try:
            if not isinstance(usage, dict):
                raise ValueError("usage is required")
            if "prompt_tokens" not in usage or "completion_tokens" not in usage:
                raise ValueError("usage token fields are required")
            prompt_tokens = usage["prompt_tokens"]
            completion_tokens = usage["completion_tokens"]
            if (
                not isinstance(prompt_tokens, int)
                or isinstance(prompt_tokens, bool)
                or not isinstance(completion_tokens, int)
                or isinstance(completion_tokens, bool)
                or prompt_tokens < 0
                or completion_tokens < 0
            ):
                raise ValueError("usage tokens must be non-negative integers")
        except (TypeError, ValueError) as exc:
            self.ledger.settle(reservation, outcome="uncertain")
            raise ProviderError("bad_output", "토큰 사용량 형식이 올바르지 않습니다.") from exc
        actual_cost_micros = int(
            ceil(
                prompt_tokens * self.settings.remote_price_input_per_million_usd
                + completion_tokens * self.settings.remote_price_output_per_million_usd
            )
        )
        try:
            self.ledger.settle(
                reservation, outcome="committed", actual_cost_micros=actual_cost_micros
            )
        except BudgetExceeded as exc:
            error = ProviderError(
                "budget_exceeded", "실제 원격 비용이 예산 한도를 초과해 결과를 버리고 HOLD합니다."
            )
            error.accounted_cost_micros = exc.actual_cost_micros
            raise error from exc
        return ProposalDraft(
            payload={"answer_sentences": sentences, "item_judgments": judgments},
            provider_mode="remote",
            model_id=self.settings.remote_model,
            model_version=model_version,
            token_usage={
                "input_tokens": prompt_tokens,
                "output_tokens": completion_tokens,
                "requests": 1,
            },
            estimated_cost_usd=actual_cost_micros / 1_000_000,
        )
