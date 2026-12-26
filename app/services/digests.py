"""제안·문서·질문 digest 계산. 승인은 현재 상태의 digest에 결속된다."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def cited_document_ids(payload: dict) -> list[str]:
    ids: list[str] = []
    sentences = payload.get("answer_sentences", [])
    if not isinstance(sentences, list):
        return ids
    for sentence in sentences:
        if not isinstance(sentence, dict):
            continue
        doc_id = sentence.get("source_document_id")
        if isinstance(doc_id, str) and doc_id not in ids:
            ids.append(doc_id)
    return sorted(ids)


def question_digest(question: dict) -> str:
    return sha256_text(
        canonical_json(
            {
                "id": question["id"],
                "text": question["text"],
                "subquestions": [
                    {"id": sub["id"], "text": sub["text"]}
                    for sub in question.get("subquestions", [])
                ],
            }
        )
    )


def compute_digests(
    question: dict,
    payload: dict,
    documents: dict[str, dict],
    *,
    provider_mode: str,
    model_id: str,
    model_version: str,
) -> dict[str, str]:
    cited = cited_document_ids(payload)
    document_repr = {}
    for doc_id in cited:
        doc = documents.get(doc_id)
        if doc is None:
            document_repr[doc_id] = None
        else:
            document_repr[doc_id] = {
                "id": doc["id"],
                "version": doc["version"],
                "effective_date": doc["effective_date"],
                "policy_key": doc["policy_key"],
                "sha256": doc["sha256"],
                "text": doc["text"],
            }
    policy_context = {
        doc_id: {
            "version": doc["version"],
            "effective_date": doc["effective_date"],
            "policy_key": doc["policy_key"],
            "sha256": doc["sha256"],
            "text": doc["text"],
        }
        for doc_id, doc in sorted(documents.items())
    }
    document_digest = sha256_text(canonical_json(document_repr))
    input_digest = sha256_text(
        canonical_json(
            {
                "question": question_digest(question),
                "documents": document_digest,
                "policy_context": policy_context,
            }
        )
    )
    proposal_digest = sha256_text(
        canonical_json(
            {
                "question_id": question["id"],
                "payload": payload,
                "provider_mode": provider_mode,
                "model_id": model_id,
                "model_version": model_version,
                "input_digest": input_digest,
                "document_digest": document_digest,
            }
        )
    )
    return {
        "input_digest": input_digest,
        "document_digest": document_digest,
        "proposal_digest": proposal_digest,
    }
