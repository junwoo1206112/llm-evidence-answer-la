"""Evidence Answer Lab 핵심 계약: 상태·전이·판정·사유 코드.

앱과 테스트가 공유하는 단일 출처다. 실제 외부 LLM·네트워크·고객 데이터는 사용하지 않는다.
"""

from __future__ import annotations

APP_NAME = "Evidence Answer Lab"
APP_VERSION = "0.1.0"
PROMPT_VERSION = "answer-proposal-1"

PROVIDER_MODES = ("fixture", "remote")

STATUSES = ("NEW", "PROPOSED", "PENDING_REVIEW", "HOLD", "APPROVED", "REJECTED")
TERMINAL_STATUSES = frozenset({"APPROVED", "REJECTED"})

# 제안 1건의 상태 전이. 새 제안은 항상 새 레코드로 만들고 HOLD 제안을 직접 되돌리지 않는다.
TRANSITIONS: dict[str, frozenset[str]] = {
    "NEW": frozenset({"PROPOSED", "HOLD"}),
    "PROPOSED": frozenset({"PENDING_REVIEW", "HOLD"}),
    "PENDING_REVIEW": frozenset({"APPROVED", "REJECTED", "HOLD"}),
    "HOLD": frozenset(),
    "APPROVED": frozenset(),
    "REJECTED": frozenset(),
}
FORBIDDEN_TRANSITIONS: tuple[tuple[str, str], ...] = (
    ("HOLD", "APPROVED"),
    ("HOLD", "REJECTED"),
)

SUPPORT_VERDICTS = ("SUPPORTED", "UNSUPPORTED", "UNCERTAIN")
REVIEW_VERDICTS = ("APPROVE", "REJECT")
REVIEW_TARGET = {"APPROVE": "APPROVED", "REJECT": "REJECTED"}

# 게이트가 이유를 기록하는 코드. 원격 제공자 실패도 제안 HOLD 사유로 남긴다.
REASON_CODES = (
    "INVALID_PROPOSAL_FORMAT",
    "INVALID_SENTENCE",
    "UNKNOWN_SUBQUESTION",
    "MISSING_SUBQUESTION",
    "UNSUPPORTED_SUBQUESTION",
    "UNCERTAIN_SUBQUESTION",
    "NO_GROUNDED_SENTENCE",
    "DOCUMENT_NOT_FOUND",
    "DOCUMENT_VERSION_MISMATCH",
    "INVALID_SPAN",
    "UNCERTAIN_CONTEXT",
    "SUPERSEDED_DOCUMENT",
    "POLICY_CONFLICT",
    "PROVIDER_DISABLED",
    "PROVIDER_BUDGET_EXCEEDED",
    "PROVIDER_INPUT_LIMIT",
    "PROVIDER_CONCURRENCY_LIMIT",
    "PROVIDER_TIMEOUT",
    "PROVIDER_RATE_LIMITED",
    "PROVIDER_UNAVAILABLE",
    "PROVIDER_BAD_OUTPUT",
)

PROVIDER_ERROR_REASON = {
    "budget_exceeded": "PROVIDER_BUDGET_EXCEEDED",
    "input_limit": "PROVIDER_INPUT_LIMIT",
    "concurrency_limit": "PROVIDER_CONCURRENCY_LIMIT",
    "timeout": "PROVIDER_TIMEOUT",
    "rate_limited": "PROVIDER_RATE_LIMITED",
    "unavailable": "PROVIDER_UNAVAILABLE",
    "bad_output": "PROVIDER_BAD_OUTPUT",
    "disabled": "PROVIDER_DISABLED",
}

ERROR_HTTP_STATUS = {
    "E_VALIDATION": 422,
    "E_NOT_FOUND": 404,
    "E_CONFLICT": 409,
    "E_FORBIDDEN": 403,
    "E_PROVIDER_DISABLED": 403,
    "E_BODY_TOO_LARGE": 413,
    "E_INTERNAL": 500,
}

EVAL_METRIC_KEYS = (
    "status_match",
    "reason_match",
    "item_verdict_match",
    "hold_recall",
    "hold_precision",
    "false_hold_rate",
    "citation_span_validity",
    "gold_citation_match",
    "unauthorized_approved",
    "provider_failure_count",
)


class InvalidTransition(Exception):
    def __init__(self, source: str, target: str) -> None:
        super().__init__(f"허용되지 않은 상태 전이입니다: {source} -> {target}")
        self.source = source
        self.target = target


def can_transition(source: str, target: str) -> bool:
    if (source, target) in FORBIDDEN_TRANSITIONS:
        return False
    return target in TRANSITIONS.get(source, frozenset())


def assert_transition(source: str, target: str) -> None:
    if not can_transition(source, target):
        raise InvalidTransition(source, target)
