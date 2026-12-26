"""근거 게이트: span·버전·하위 질문·정책 충돌·메타데이터를 결정론적으로 검사한다.

원문 일치는 형식 검증일 뿐 사실성·관련성을 보장하지 않는다. 하나라도 문제가 있으면 제안은 HOLD다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.domain import SUPPORT_VERDICTS


@dataclass(frozen=True)
class GateReason:
    code: str
    message: str
    subquestion_id: str | None = None
    sentence_index: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "subquestion_id": self.subquestion_id,
            "sentence_index": self.sentence_index,
        }


def _version_key(version: str) -> tuple[int, ...]:
    parts = re.findall(r"\d+", str(version))
    return tuple(int(part) for part in parts) if parts else (-1,)


def _span_ok(doc_text: str, start: Any, end: Any, excerpt: Any) -> bool:
    if (
        not isinstance(start, int)
        or isinstance(start, bool)
        or not isinstance(end, int)
        or isinstance(end, bool)
    ):
        return False
    if not 0 <= start < end <= len(doc_text):
        return False
    return isinstance(excerpt, str) and doc_text[start:end] == excerpt


def gate_proposal(
    question: dict, payload: Any, documents: dict[str, dict]
) -> tuple[GateReason, ...]:
    reasons: list[GateReason] = []
    if not isinstance(payload, dict):
        return (GateReason("INVALID_PROPOSAL_FORMAT", "제안 본문이 객체가 아닙니다."),)

    sentences = payload.get("answer_sentences")
    judgments = payload.get("item_judgments")
    if not isinstance(sentences, list) or not isinstance(judgments, list):
        return (
            GateReason(
                "INVALID_PROPOSAL_FORMAT",
                "answer_sentences와 item_judgments는 배열이어야 합니다.",
            ),
        )

    subquestions = {sub["id"]: sub for sub in question.get("subquestions", [])}
    verdicts: dict[str, str] = {}
    for judgment in judgments:
        if not isinstance(judgment, dict):
            reasons.append(
                GateReason("INVALID_PROPOSAL_FORMAT", "항목 판정 형식이 잘못되었습니다.")
            )
            continue
        sub_id = judgment.get("subquestion_id")
        verdict = judgment.get("verdict")
        if not isinstance(sub_id, str) or not sub_id:
            reasons.append(
                GateReason("INVALID_PROPOSAL_FORMAT", "하위 항목 ID는 문자열이어야 합니다.")
            )
            continue
        if sub_id not in subquestions:
            reasons.append(
                GateReason(
                    "UNKNOWN_SUBQUESTION",
                    f"질문에 없는 하위 항목입니다: {sub_id}",
                    subquestion_id=str(sub_id),
                )
            )
            continue
        if sub_id in verdicts:
            reasons.append(
                GateReason(
                    "INVALID_PROPOSAL_FORMAT",
                    f"하위 항목 판정이 중복되었습니다: {sub_id}",
                    subquestion_id=sub_id,
                )
            )
            continue
        if verdict not in SUPPORT_VERDICTS:
            reasons.append(
                GateReason(
                    "INVALID_PROPOSAL_FORMAT",
                    f"허용되지 않은 항목 판정입니다: {verdict}",
                    subquestion_id=sub_id,
                )
            )
            continue
        verdicts[sub_id] = verdict

    for sub_id in subquestions:
        if sub_id not in verdicts:
            reasons.append(
                GateReason(
                    "MISSING_SUBQUESTION",
                    "질문 하위 항목에 대한 판정이 빠졌습니다.",
                    subquestion_id=sub_id,
                )
            )
        elif verdicts[sub_id] == "UNSUPPORTED":
            reasons.append(
                GateReason(
                    "UNSUPPORTED_SUBQUESTION",
                    "문서 근거로 지원할 수 없는 하위 항목이 있습니다.",
                    subquestion_id=sub_id,
                )
            )
        elif verdicts[sub_id] == "UNCERTAIN":
            reasons.append(
                GateReason(
                    "UNCERTAIN_SUBQUESTION",
                    "근거가 불확실한 하위 항목이 있습니다.",
                    subquestion_id=sub_id,
                )
            )

    covered: set[str] = set()
    cited_docs: dict[str, dict] = {}
    for index, sentence in enumerate(sentences):
        if not isinstance(sentence, dict):
            reasons.append(
                GateReason(
                    "INVALID_SENTENCE", "답변 문장 형식이 잘못되었습니다.", sentence_index=index
                )
            )
            continue
        text = sentence.get("text")
        sub_ids = sentence.get("subquestion_ids")
        if not isinstance(text, str) or not text.strip():
            reasons.append(
                GateReason(
                    "INVALID_SENTENCE", "빈 답변 문장은 허용되지 않습니다.", sentence_index=index
                )
            )
        if not isinstance(sub_ids, list) or not sub_ids:
            reasons.append(
                GateReason(
                    "INVALID_SENTENCE",
                    "답변 문장에 연결된 하위 항목이 없습니다.",
                    sentence_index=index,
                )
            )
            sub_ids = []
        valid_ids: list[str] = []
        for sub_id in sub_ids:
            if not isinstance(sub_id, str) or not sub_id:
                reasons.append(
                    GateReason(
                        "INVALID_SENTENCE",
                        "답변 문장이 참조하는 하위 항목 ID는 문자열이어야 합니다.",
                        sentence_index=index,
                    )
                )
                continue
            if sub_id not in subquestions:
                reasons.append(
                    GateReason(
                        "UNKNOWN_SUBQUESTION",
                        f"답변 문장이 질문에 없는 하위 항목을 참조합니다: {sub_id}",
                        subquestion_id=str(sub_id),
                        sentence_index=index,
                    )
                )
                continue
            valid_ids.append(sub_id)
            if verdicts.get(sub_id) == "SUPPORTED":
                covered.add(sub_id)

        doc_id = sentence.get("source_document_id")
        doc = documents.get(doc_id) if isinstance(doc_id, str) else None
        if doc is None:
            reasons.append(
                GateReason(
                    "DOCUMENT_NOT_FOUND",
                    f"출처 문서를 찾을 수 없습니다: {doc_id}",
                    subquestion_id=valid_ids[0] if valid_ids else None,
                    sentence_index=index,
                )
            )
            continue
        cited_docs[doc["id"]] = doc
        if sentence.get("source_version") != doc["version"]:
            reasons.append(
                GateReason(
                    "DOCUMENT_VERSION_MISMATCH",
                    f"문서 버전이 현재 버전과 다릅니다: {doc['id']} v{sentence.get('source_version')} != v{doc['version']}",
                    subquestion_id=valid_ids[0] if valid_ids else None,
                    sentence_index=index,
                )
            )
        if not _span_ok(
            doc["text"], sentence.get("start"), sentence.get("end"), sentence.get("excerpt")
        ):
            reasons.append(
                GateReason(
                    "INVALID_SPAN",
                    f"문자 범위·발췌가 원문과 일치하지 않습니다: {doc['id']}",
                    subquestion_id=valid_ids[0] if valid_ids else None,
                    sentence_index=index,
                )
            )
        if doc.get("effective_date") in (None, ""):
            reasons.append(
                GateReason(
                    "UNCERTAIN_CONTEXT",
                    f"문서 적용일 메타데이터가 없어 시점을 확인할 수 없습니다: {doc['id']}",
                    subquestion_id=valid_ids[0] if valid_ids else None,
                    sentence_index=index,
                )
            )

    for sub_id, verdict in verdicts.items():
        if verdict == "SUPPORTED" and sub_id not in covered:
            reasons.append(
                GateReason(
                    "NO_GROUNDED_SENTENCE",
                    "지원된다고 판정한 하위 항목에 근거 문장이 없습니다.",
                    subquestion_id=sub_id,
                )
            )

    versions_by_key: dict[str, set[str]] = {}
    for doc in cited_docs.values():
        versions_by_key.setdefault(doc["policy_key"], set()).add(doc["version"])
    conflict_keys = sorted(key for key, versions in versions_by_key.items() if len(versions) > 1)
    for key in conflict_keys:
        reasons.append(
            GateReason(
                "POLICY_CONFLICT",
                f"상충하는 정책 버전을 함께 인용했습니다: {key}",
            )
        )
    for doc_id in sorted(cited_docs):
        doc = cited_docs[doc_id]
        if doc["policy_key"] in conflict_keys:
            continue
        newer = [
            other
            for other in documents.values()
            if other["policy_key"] == doc["policy_key"]
            and _version_key(other["version"]) > _version_key(doc["version"])
        ]
        if newer:
            reasons.append(
                GateReason(
                    "SUPERSEDED_DOCUMENT",
                    f"폐지된 문서 버전을 인용했습니다: {doc['id']} v{doc['version']} (최신 v{newer[0]['version']})",
                )
            )

    deduped: dict[tuple, GateReason] = {}
    for reason in reasons:
        key = (reason.code, reason.subquestion_id, reason.sentence_index, reason.message)
        deduped.setdefault(key, reason)
    ordered = sorted(
        deduped.values(),
        key=lambda item: (
            item.code,
            item.sentence_index if item.sentence_index is not None else -1,
            item.subquestion_id or "",
            item.message,
        ),
    )
    return tuple(ordered)
