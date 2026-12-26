"""Provider 계약과 구현."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class ProviderError(Exception):
    """제공자 실패는 조용한 fallback 없이 HOLD 사유 코드로 매핑된다."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.cost_status = "not_sent"
        self.accounted_cost_micros = 0
        self.budget_run_id: str | None = None


@dataclass
class ProposalDraft:
    payload: dict[str, Any]
    provider_mode: str
    model_id: str
    model_version: str
    token_usage: dict[str, Any] = field(default_factory=dict)
    estimated_cost_usd: float = 0.0
