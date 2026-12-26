"""결정론적 키워드 검색. 문서에 없는 내용을 추측하지 않고 후보만 반환한다."""

from __future__ import annotations

import re

STOPWORDS = frozenset(
    {
        "대한",
        "관련",
        "경우",
        "때는",
        "해야",
        "한다",
        "있는지",
        "있나",
        "무엇",
        "어떻게",
        "언제",
        "얼마",
        "얼마인가",
        "며칠",
        "하나요",
        "인가요",
        "무엇인지",
        "그리고",
        "또는",
        "현행",
        "현재",
        "기준",
        "정책",
        "규정",
        "지침",
        "문서",
        "질문",
        "한도",
        "기한",
        "사용",
        "가능한가",
        "가능",
        "여부",
        "어떤",
        "어느",
        "무슨",
        "몇",
        "알려",
        "주세요",
        "있나요",
        "되는지",
        "되나요",
        "인지",
        "대해",
        "위해",
        "통해",
        "따라",
        "모든",
        "각",
        "및",
        "또",
        "수",
        "것",
        "등",
        "때",
        "이내",
        "이상",
        "미만",
        "초과",
        "이하",
        "연간",
        "월",
        "일",
    }
)

_TOKEN_RE = re.compile(r"[가-힣A-Za-z0-9]{2,}")


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    seen: set[str] = set()
    for raw in _TOKEN_RE.findall(text.lower()):
        token = raw
        if token in STOPWORDS or len(token) < 2:
            continue
        if token not in seen:
            seen.add(token)
            tokens.append(token)
    return tokens


def retrieve_candidates(
    question: dict, documents: list[dict], *, limit: int = 5
) -> list[dict]:
    query_parts = [question.get("text", "")]
    query_parts.extend(sub.get("text", "") for sub in question.get("subquestions", []))
    tokens = set(tokenize(" ".join(query_parts)))
    if not tokens:
        return []
    scored: list[dict] = []
    for doc in documents:
        haystack = f"{doc['title']}\n{doc['text']}".lower()
        matched = sorted(token for token in tokens if token in haystack)
        if not matched:
            continue
        title_bonus = sum(1 for token in matched if token in doc["title"].lower())
        score = len(matched) + min(title_bonus, 2)
        scored.append(
            {
                "document_id": doc["id"],
                "title": doc["title"],
                "version": doc["version"],
                "effective_date": doc["effective_date"],
                "policy_key": doc["policy_key"],
                "score": score,
                "matched_tokens": matched,
                "snippet": _snippet(doc["text"], matched[0]),
            }
        )
    scored.sort(key=lambda item: (-item["score"], item["document_id"]))
    return scored[:limit]


def _snippet(text: str, token: str) -> str:
    position = text.lower().find(token.lower())
    if position < 0:
        return text[:120]
    start = max(0, position - 40)
    end = min(len(text), position + 80)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(text) else ""
    return f"{prefix}{text[start:end].replace(chr(10), ' ')}{suffix}"
