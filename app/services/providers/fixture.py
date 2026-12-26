"""고정 fixture provider. 외부 요청·네트워크·비용이 없다."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.services.providers.base import ProposalDraft

FIXTURE_MODEL_ID = "fixture-provider"
FIXTURE_MODEL_VERSION = "fixture-1.0.0"


class FixtureProvider:
    provider_mode = "fixture"

    def __init__(self, fixtures_dir: Path) -> None:
        path = fixtures_dir / "provider_proposals.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        proposals = data.get("proposals", {})
        if not isinstance(proposals, dict):
            raise ValueError("provider_proposals.json의 proposals가 객체가 아닙니다.")
        self._proposals: dict[str, dict] = proposals

    def generate(self, question: dict, candidates: list[dict] | None = None) -> ProposalDraft:
        payload = self._proposals.get(question["id"])
        if payload is None:
            payload = {
                "answer_sentences": [],
                "item_judgments": [
                    {
                        "subquestion_id": sub["id"],
                        "verdict": "UNCERTAIN",
                        "reason": "fixture에 준비된 제안이 없습니다.",
                    }
                    for sub in question.get("subquestions", [])
                ],
            }
        return ProposalDraft(
            payload=json.loads(json.dumps(payload, ensure_ascii=False)),
            provider_mode=self.provider_mode,
            model_id=FIXTURE_MODEL_ID,
            model_version=FIXTURE_MODEL_VERSION,
            token_usage={"input_tokens": 0, "output_tokens": 0, "requests": 0},
            estimated_cost_usd=0.0,
        )


def ensure_fixture_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("fixture payload must be an object")
    return payload
