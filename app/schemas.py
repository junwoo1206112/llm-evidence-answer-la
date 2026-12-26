"""API 요청 스키마. 모든 변경 API 본문은 Pydantic으로 검증한다."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class SubquestionCreate(BaseModel):
    id: str | None = Field(default=None, min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=500)

    @field_validator("text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("공백만으로는 입력할 수 없습니다.")
        return value


class QuestionCreate(BaseModel):
    id: str | None = Field(default=None, min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=1000)
    subquestions: list[SubquestionCreate] = Field(min_length=1, max_length=10)
    split: str | None = Field(default=None, max_length=40)
    group: str | None = Field(default=None, max_length=40)
    case_type: str | None = Field(default=None, max_length=60)

    @field_validator("text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("공백만으로는 입력할 수 없습니다.")
        return value


class ProposalCreate(BaseModel):
    provider_mode: Literal["fixture", "remote"] | None = None


class ReviewCreate(BaseModel):
    verdict: Literal["APPROVE", "REJECT"]
    reviewer_alias: str = Field(min_length=1, max_length=40)
    reason: str = Field(min_length=1, max_length=500)
    proposal_digest: str = Field(min_length=16, max_length=128)
    idempotency_key: str = Field(min_length=4, max_length=120)

    @field_validator("reviewer_alias", "reason", "proposal_digest", "idempotency_key")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("공백만으로는 입력할 수 없습니다.")
        return value
