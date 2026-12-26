"""검토 서비스: 합성 자료 적재, 제안 생성·게이트, 사람 판정, 감사 이력."""

from __future__ import annotations

import hmac
import json
import sqlite3
import uuid
from datetime import UTC, datetime
from time import perf_counter
from typing import Any

from app.config import Settings
from app.db import Database
from app.domain import (
    PROVIDER_ERROR_REASON,
    REASON_CODES,
    REVIEW_TARGET,
    REVIEW_VERDICTS,
    TERMINAL_STATUSES,
    InvalidTransition,
    assert_transition,
)
from app.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ProviderDisabledError,
    ValidationError,
)
from app.services.budget import BudgetLedger
from app.services.digests import canonical_json, compute_digests, sha256_text
from app.services.gate import gate_proposal
from app.services.providers import FixtureProvider, ProposalDraft, ProviderError
from app.services.providers.remote import RemoteProvider
from app.services.retrieval import retrieve_candidates


def utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _json_loads(raw: str | None, default: Any = None) -> Any:
    if raw is None or raw == "":
        return default
    return json.loads(raw)


def _doc_from_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "version": row["version"],
        "effective_date": row["effective_date"],
        "policy_key": row["policy_key"],
        "category": row["category"],
        "policy_group": row["policy_group"],
        "split": row["dataset_split"],
        "text": row["text"],
        "sha256": row["sha256"],
    }


def _review_from_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "proposal_id": row["proposal_id"],
        "reviewer_alias": row["reviewer_alias"],
        "verdict": row["verdict"],
        "reason": row["reason"],
        "proposal_digest": row["proposal_digest"],
        "document_digest": row["document_digest"],
        "idempotency_key": row["idempotency_key"],
        "created_at": row["created_at"],
    }


class ReviewService:
    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db
        self.fixture_provider = FixtureProvider(settings.fixtures_dir)
        self.remote_provider: RemoteProvider | None = None
        self.remote_config_error: str | None = None
        self.budget_ledger: BudgetLedger | None = None
        if settings.allow_remote_llm:
            self.budget_ledger = BudgetLedger(db)
            try:
                self.remote_provider = RemoteProvider(settings, self.budget_ledger)
            except ValueError as exc:
                self.remote_config_error = str(exc)

    # ------------------------------------------------------------------ seed/read
    def seed_fixtures(self) -> dict[str, int]:
        docs = json.loads(
            (self.settings.fixtures_dir / "documents.json").read_text(encoding="utf-8")
        )["documents"]
        questions = json.loads(
            (self.settings.fixtures_dir / "questions.json").read_text(encoding="utf-8")
        )["questions"]
        now = utcnow()
        inserted_docs = 0
        inserted_questions = 0
        with self.db.write() as connection:
            for doc in docs:
                cursor = connection.execute(
                    """
                    INSERT OR IGNORE INTO documents (
                        id, title, version, effective_date, policy_key, category,
                        policy_group, dataset_split, text, sha256, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        doc["id"],
                        doc["title"],
                        doc["version"],
                        doc["effective_date"],
                        doc["policy_key"],
                        doc["category"],
                        doc["group"],
                        doc["split"],
                        doc["text"],
                        doc["sha256"],
                        now,
                    ),
                )
                inserted_docs += cursor.rowcount
            for question in questions:
                cursor = connection.execute(
                    """
                    INSERT OR IGNORE INTO questions (
                        id, text, dataset_split, policy_group, case_type, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        question["id"],
                        question["text"],
                        question["split"],
                        question["group"],
                        question["case_type"],
                        now,
                    ),
                )
                if cursor.rowcount:
                    inserted_questions += 1
                    for ordinal, sub in enumerate(question["subquestions"]):
                        connection.execute(
                            "INSERT OR IGNORE INTO subquestions (id, question_id, ordinal, text) "
                            "VALUES (?, ?, ?, ?)",
                            (sub["id"], question["id"], ordinal, sub["text"]),
                        )
        return {
            "documents_inserted": inserted_docs,
            "questions_inserted": inserted_questions,
            "documents_total": len(self.list_documents()),
            "questions_total": len(self.list_questions()),
        }

    def list_documents(self) -> list[dict[str, Any]]:
        with self.db.read() as connection:
            rows = connection.execute("SELECT * FROM documents ORDER BY id").fetchall()
        return [
            {
                "id": row["id"],
                "title": row["title"],
                "version": row["version"],
                "effective_date": row["effective_date"],
                "policy_key": row["policy_key"],
                "category": row["category"],
                "group": row["policy_group"],
                "split": row["dataset_split"],
                "sha256": row["sha256"],
            }
            for row in rows
        ]

    def get_document(self, document_id: str) -> dict[str, Any]:
        with self.db.read() as connection:
            row = connection.execute(
                "SELECT * FROM documents WHERE id = ?", (document_id,)
            ).fetchone()
        if row is None:
            raise NotFoundError("문서를 찾을 수 없습니다.")
        return _doc_from_row(row)

    def _documents_map(self, connection: sqlite3.Connection) -> dict[str, dict[str, Any]]:
        rows = connection.execute("SELECT * FROM documents ORDER BY id").fetchall()
        return {row["id"]: _doc_from_row(row) for row in rows}

    def _question(self, connection: sqlite3.Connection, question_id: str) -> dict[str, Any] | None:
        row = connection.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone()
        if row is None:
            return None
        subs = connection.execute(
            "SELECT id, ordinal, text FROM subquestions WHERE question_id = ? ORDER BY ordinal",
            (question_id,),
        ).fetchall()
        return {
            "id": row["id"],
            "text": row["text"],
            "split": row["dataset_split"],
            "group": row["policy_group"],
            "case_type": row["case_type"],
            "created_at": row["created_at"],
            "subquestions": [
                {"id": sub["id"], "ordinal": sub["ordinal"], "text": sub["text"]} for sub in subs
            ],
        }

    def get_question(self, question_id: str) -> dict[str, Any]:
        with self.db.read() as connection:
            question = self._question(connection, question_id)
            if question is None:
                raise NotFoundError("질문을 찾을 수 없습니다.")
        return question

    def list_questions(self) -> list[dict[str, Any]]:
        with self.db.read() as connection:
            rows = connection.execute("SELECT id FROM questions ORDER BY id").fetchall()
            items = []
            for row in rows:
                question = self._question(connection, row["id"])
                assert question is not None
                latest = connection.execute(
                    "SELECT id, status, provider_mode, created_at FROM proposals "
                    "WHERE question_id = ? ORDER BY created_at DESC, id DESC LIMIT 1",
                    (row["id"],),
                ).fetchone()
                proposal_count = connection.execute(
                    "SELECT COUNT(*) AS count FROM proposals WHERE question_id = ?",
                    (row["id"],),
                ).fetchone()["count"]
                question["latest_proposal"] = dict(latest) if latest else None
                question["proposal_count"] = proposal_count
                items.append(question)
        return items

    def proposals_for_question(self, question_id: str) -> list[dict[str, Any]]:
        self.get_question(question_id)
        with self.db.read() as connection:
            rows = connection.execute(
                "SELECT id, status, provider_mode, model_id, model_version, created_at "
                "FROM proposals WHERE question_id = ? ORDER BY created_at DESC, id DESC",
                (question_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def create_question(self, payload: dict[str, Any]) -> dict[str, Any]:
        text = str(payload.get("text", "")).strip()
        subquestions = payload.get("subquestions") or []
        if not text:
            raise ValidationError("질문 텍스트는 필수입니다.")
        if not isinstance(subquestions, list) or not subquestions:
            raise ValidationError("하위 질문이 하나 이상 필요합니다.")
        question_id = (
            payload.get("id") or ""
        ).strip() or f"Q-CUSTOM-{uuid.uuid4().hex[:8].upper()}"
        sub_ids: set[str] = set()
        normalized_subs: list[tuple[str, str]] = []
        for index, raw in enumerate(subquestions):
            if isinstance(raw, str):
                sub_text = raw.strip()
                sub_id = f"{question_id}-{chr(97 + index)}"
            elif isinstance(raw, dict):
                sub_text = str(raw.get("text", "")).strip()
                sub_id = str(raw.get("id") or f"{question_id}-{chr(97 + index)}").strip()
            else:
                raise ValidationError("하위 질문 형식이 올바르지 않습니다.")
            if not sub_text:
                raise ValidationError("하위 질문 텍스트는 비어 있을 수 없습니다.")
            if not sub_id:
                raise ValidationError("하위 질문 ID는 비어 있을 수 없습니다.")
            if sub_id in sub_ids:
                raise ValidationError("하위 질문 ID가 중복되었습니다.")
            sub_ids.add(sub_id)
            normalized_subs.append((sub_id, sub_text))
        now = utcnow()
        with self.db.write() as connection:
            if connection.execute(
                "SELECT 1 FROM questions WHERE id = ?", (question_id,)
            ).fetchone():
                raise ConflictError(f"이미 존재하는 질문 ID입니다: {question_id}")
            connection.execute(
                "INSERT INTO questions (id, text, dataset_split, policy_group, case_type, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    question_id,
                    text,
                    str(payload.get("split") or "custom"),
                    str(payload.get("group") or "custom"),
                    str(payload.get("case_type") or "custom"),
                    now,
                ),
            )
            try:
                for ordinal, (sub_id, sub_text) in enumerate(normalized_subs):
                    connection.execute(
                        "INSERT INTO subquestions (id, question_id, ordinal, text) VALUES (?, ?, ?, ?)",
                        (sub_id, question_id, ordinal, sub_text),
                    )
            except sqlite3.IntegrityError as exc:
                raise ConflictError(f"하위 질문 ID가 이미 존재합니다: {sub_id}") from exc
        return self.get_question(question_id)

    def candidates(self, question_id: str) -> list[dict[str, Any]]:
        question = self.get_question(question_id)
        with self.db.read() as connection:
            documents = list(self._documents_map(connection).values())
        return retrieve_candidates(question, documents, limit=5)

    # ------------------------------------------------------------------ proposals
    def _provider_for(self, provider_mode: str):
        if provider_mode == "fixture":
            return self.fixture_provider
        if provider_mode == "remote":
            if not self.settings.allow_remote_llm:
                raise ProviderDisabledError(
                    "원격 LLM 모드는 기본 비활성입니다. ALLOW_REMOTE_LLM=true와 예산 설정이 필요합니다."
                )
            if self.remote_provider is None:
                raise ProviderDisabledError(
                    self.remote_config_error or "원격 provider가 구성되지 않았습니다."
                )
            return self.remote_provider
        raise ValidationError(f"알 수 없는 provider_mode입니다: {provider_mode}")

    def create_proposal(
        self,
        question_id: str,
        provider_mode: str | None = None,
        *,
        review_token: str | None = None,
    ) -> dict[str, Any]:
        mode = provider_mode or "fixture"
        if mode == "remote":
            # 비용이 발생할 수 있는 원격 제안 생성은 로컬 검토 권한이 있어야 한다.
            self._require_review_token(review_token)
        provider = self._provider_for(mode)
        with self.db.read() as connection:
            question = self._question(connection, question_id)
            if question is None:
                raise NotFoundError("질문을 찾을 수 없습니다.")
            documents = self._documents_map(connection)
        candidates = retrieve_candidates(question, list(documents.values()), limit=5)
        started = perf_counter()
        try:
            if mode == "remote":
                draft = provider.generate(
                    question,
                    candidates,
                    budget_run_id=self.settings.remote_run_id,
                    documents=documents,
                )
            else:
                draft = provider.generate(question, candidates)
        except ProviderError as exc:
            latency_ms = (perf_counter() - started) * 1000.0
            return self._create_provider_failure_proposal(
                question, documents, mode, exc, latency_ms
            )
        except Exception:  # noqa: BLE001 - 제공자 처리의 예상치 못한 실패도 HOLD로 기록
            latency_ms = (perf_counter() - started) * 1000.0
            return self._create_provider_failure_proposal(
                question,
                documents,
                mode,
                ProviderError("unavailable", "제공자 처리 중 예상치 못한 오류가 발생했습니다."),
                latency_ms,
            )
        latency_ms = (perf_counter() - started) * 1000.0
        assert isinstance(draft, ProposalDraft)
        reasons = gate_proposal(question, draft.payload, documents)
        status = "HOLD" if reasons else "PENDING_REVIEW"
        reason_list = [reason.to_dict() for reason in reasons]
        for reason in reason_list:
            if reason["code"] not in REASON_CODES:
                raise ValueError(f"알 수 없는 gate reason code: {reason['code']}")
        digests = compute_digests(
            question,
            draft.payload,
            documents,
            provider_mode=draft.provider_mode,
            model_id=draft.model_id,
            model_version=draft.model_version,
        )
        proposal_id = f"P-{uuid.uuid4().hex[:12]}"
        now = utcnow()
        with self.db.write() as connection:
            connection.execute(
                """
                INSERT INTO proposals (
                    id, question_id, provider_mode, model_id, model_version, payload_json,
                    status, reasons_json, input_digest, document_digest, digest,
                    token_usage_json, estimated_cost_usd, latency_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    proposal_id,
                    question_id,
                    draft.provider_mode,
                    draft.model_id,
                    draft.model_version,
                    json.dumps(draft.payload, ensure_ascii=False),
                    status,
                    json.dumps(reason_list, ensure_ascii=False),
                    digests["input_digest"],
                    digests["document_digest"],
                    digests["proposal_digest"],
                    json.dumps(draft.token_usage, ensure_ascii=False),
                    float(draft.estimated_cost_usd),
                    round(latency_ms, 3),
                    now,
                ),
            )
            self._insert_audit(
                connection,
                proposal_id,
                "PROPOSAL_CREATED",
                f"provider:{draft.model_id}",
                {
                    "question_id": question_id,
                    "provider_mode": draft.provider_mode,
                    "model_id": draft.model_id,
                    "model_version": draft.model_version,
                },
                now,
            )
            self._insert_audit(
                connection,
                proposal_id,
                "GATE_EVALUATED",
                "gate",
                {
                    "status": status,
                    "reason_codes": sorted({item["code"] for item in reason_list}),
                    "reasons": reason_list,
                },
                now,
            )
        return self.get_proposal(proposal_id)

    def _create_provider_failure_proposal(
        self,
        question: dict[str, Any],
        documents: dict[str, dict[str, Any]],
        mode: str,
        exc: ProviderError,
        latency_ms: float,
    ) -> dict[str, Any]:
        code = PROVIDER_ERROR_REASON.get(exc.kind, "PROVIDER_UNAVAILABLE")
        payload = {"answer_sentences": [], "item_judgments": []}
        digest_info = compute_digests(
            question,
            payload,
            documents,
            provider_mode=mode,
            model_id="remote-provider",
            model_version="unavailable",
        )
        proposal_id = f"P-{uuid.uuid4().hex[:12]}"
        now = utcnow()
        reason_list = [
            {"code": code, "message": exc.message, "subquestion_id": None, "sentence_index": None}
        ]
        accounting = {
            "status": exc.cost_status,
            "accounted_cost_usd": exc.accounted_cost_micros / 1_000_000,
            "budget_run_id": exc.budget_run_id,
        }
        with self.db.write() as connection:
            connection.execute(
                """
                INSERT INTO proposals (
                    id, question_id, provider_mode, model_id, model_version, payload_json,
                    status, reasons_json, input_digest, document_digest, digest,
                    token_usage_json, estimated_cost_usd, latency_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'HOLD', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    proposal_id,
                    question["id"],
                    mode,
                    "remote-provider",
                    "unavailable",
                    json.dumps(payload, ensure_ascii=False),
                    json.dumps(reason_list, ensure_ascii=False),
                    digest_info["input_digest"],
                    digest_info["document_digest"],
                    digest_info["proposal_digest"],
                    json.dumps({"_accounting": accounting}, ensure_ascii=False),
                    accounting["accounted_cost_usd"],
                    round(latency_ms, 3),
                    now,
                ),
            )
            self._insert_audit(
                connection,
                proposal_id,
                "PROPOSAL_CREATED",
                "provider:remote-provider",
                {"question_id": question["id"], "provider_mode": mode, "failure": code},
                now,
            )
            self._insert_audit(
                connection,
                proposal_id,
                "GATE_EVALUATED",
                "gate",
                {"status": "HOLD", "reason_codes": [code], "reasons": reason_list},
                now,
            )
        return self.get_proposal(proposal_id)

    def get_proposal(self, proposal_id: str) -> dict[str, Any]:
        with self.db.read() as connection:
            row = connection.execute(
                "SELECT * FROM proposals WHERE id = ?", (proposal_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("제안을 찾을 수 없습니다.")
            question = self._question(connection, row["question_id"])
            assert question is not None
            documents = self._documents_map(connection)
            review_rows = connection.execute(
                "SELECT * FROM reviews WHERE proposal_id = ? ORDER BY id", (proposal_id,)
            ).fetchall()
        payload = _json_loads(row["payload_json"], {})
        reasons = _json_loads(row["reasons_json"], [])
        digests = compute_digests(
            question,
            payload,
            documents,
            provider_mode=row["provider_mode"],
            model_id=row["model_id"],
            model_version=row["model_version"],
        )
        current_digest = digests["proposal_digest"]
        return {
            "id": row["id"],
            "question_id": row["question_id"],
            "provider_mode": row["provider_mode"],
            "model_id": row["model_id"],
            "model_version": row["model_version"],
            "status": row["status"],
            "payload": payload,
            "reasons": reasons,
            "reason_codes": sorted({item["code"] for item in reasons}),
            "input_digest": digests["input_digest"],
            "document_digest": digests["document_digest"],
            "digest": current_digest,
            "stored_digest": row["digest"],
            "digest_stale": current_digest != row["digest"],
            "token_usage": {
                key: value
                for key, value in _json_loads(row["token_usage_json"], {}).items()
                if key != "_accounting"
            },
            "cost_accounting": _json_loads(row["token_usage_json"], {}).get(
                "_accounting",
                {
                    "status": "committed" if row["provider_mode"] == "remote" else "not_applicable",
                    "accounted_cost_usd": row["estimated_cost_usd"],
                    "budget_run_id": None,
                },
            ),
            "estimated_cost_usd": row["estimated_cost_usd"],
            "latency_ms": row["latency_ms"],
            "created_at": row["created_at"],
            "question": question,
            "reviews": [_review_from_row(review) for review in review_rows],
        }

    def events(self, proposal_id: str) -> list[dict[str, Any]]:
        with self.db.read() as connection:
            if not connection.execute(
                "SELECT 1 FROM proposals WHERE id = ?", (proposal_id,)
            ).fetchone():
                raise NotFoundError("제안을 찾을 수 없습니다.")
            rows = connection.execute(
                "SELECT * FROM audit_events WHERE proposal_id = ? ORDER BY id", (proposal_id,)
            ).fetchall()
        return [
            {
                "event_id": row["id"],
                "proposal_id": row["proposal_id"],
                "event_type": row["event_type"],
                "actor": row["actor"],
                "payload": _json_loads(row["payload_json"], {}),
                "payload_digest": row["payload_digest"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    # ------------------------------------------------------------------ reviews
    def _require_review_token(self, review_token: str | None) -> None:
        expected = self.settings.review_token
        if not expected:
            raise ForbiddenError(
                "로컬 검토 권한이 설정되지 않았습니다. REVIEW_TOKEN 환경 변수를 설정하세요."
            )
        try:
            supplied_bytes = (
                (review_token or "").encode("utf-8") if isinstance(review_token, str) else b""
            )
            matches = bool(review_token) and hmac.compare_digest(
                supplied_bytes, expected.encode("utf-8")
            )
        except (TypeError, ValueError):
            matches = False
        if not matches:
            raise ForbiddenError(
                "로컬 검토 권한이 없습니다. reviewer_alias만으로는 승인할 수 없습니다."
            )

    def review_proposal(
        self,
        proposal_id: str,
        *,
        verdict: str,
        reviewer_alias: str,
        reason: str,
        proposal_digest: str,
        idempotency_key: str,
        review_token: str | None,
    ) -> dict[str, Any]:
        self._require_review_token(review_token)
        if verdict not in REVIEW_VERDICTS:
            raise ValidationError("verdict는 APPROVE 또는 REJECT여야 합니다.")
        alias = (reviewer_alias or "").strip()
        cleaned_reason = (reason or "").strip()
        if not alias:
            raise ValidationError("검토자 별칭은 필수입니다.")
        if not cleaned_reason:
            raise ValidationError("검토 사유는 필수입니다.")
        key = (idempotency_key or "").strip()
        if not key:
            raise ValidationError("idempotency_key는 필수입니다.")
        target = REVIEW_TARGET[verdict]
        request_digest = sha256_text(
            canonical_json(
                {
                    "proposal_id": proposal_id,
                    "verdict": verdict,
                    "reviewer_alias": alias,
                    "reason": cleaned_reason,
                    "proposal_digest": proposal_digest,
                }
            )
        )
        replay_review: dict[str, Any] | None = None
        new_review: dict[str, Any] | None = None
        replay = False
        with self.db.write() as connection:
            row = connection.execute(
                "SELECT * FROM proposals WHERE id = ?", (proposal_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("제안을 찾을 수 없습니다.")
            existing = connection.execute(
                "SELECT * FROM reviews WHERE proposal_id = ? AND idempotency_key = ?",
                (proposal_id, key),
            ).fetchone()
            if existing is not None:
                if existing["request_digest"] != request_digest:
                    raise ConflictError(
                        "같은 멱등키에 다른 검토 요청 본문이 전송되었습니다. 새 멱등키로 다시 시도하세요."
                    )
                replay_review = _review_from_row(existing)
                replay = True
            else:
                question = self._question(connection, row["question_id"])
                assert question is not None
                documents = self._documents_map(connection)
                payload = _json_loads(row["payload_json"], {})
                digests = compute_digests(
                    question,
                    payload,
                    documents,
                    provider_mode=row["provider_mode"],
                    model_id=row["model_id"],
                    model_version=row["model_version"],
                )
                if row["digest"] != digests["proposal_digest"]:
                    raise ConflictError(
                        "제안·질문·원문이 변경되었습니다. 이전 제안은 판정할 수 없으니 새 제안을 생성하세요."
                    )
                if proposal_digest != digests["proposal_digest"]:
                    raise ConflictError(
                        "제안·질문·원문이 변경되어 이전 digest로 판정할 수 없습니다. 새로고침 후 다시 시도하세요."
                    )
                if row["status"] == "HOLD":
                    raise ConflictError(
                        "HOLD 제안은 직접 승인하거나 반려할 수 없습니다. 새 제안을 생성해 재검증하세요."
                    )
                if row["status"] in TERMINAL_STATUSES:
                    raise ConflictError(
                        "이미 판정된 제안입니다. 새 제안이 필요하면 새로 생성하세요."
                    )
                try:
                    assert_transition("PENDING_REVIEW", target)
                except InvalidTransition as exc:
                    raise ConflictError(str(exc)) from exc
                updated = connection.execute(
                    "UPDATE proposals SET status = ? WHERE id = ? AND status = 'PENDING_REVIEW'",
                    (target, proposal_id),
                )
                if updated.rowcount != 1:
                    raise ConflictError(
                        "다른 판정이 먼저 기록되었습니다. 새로고침 후 다시 시도하세요."
                    )
                now = utcnow()
                try:
                    cursor = connection.execute(
                        """
                        INSERT INTO reviews (
                            proposal_id, reviewer_alias, verdict, reason, proposal_digest,
                            document_digest, idempotency_key, request_digest, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            proposal_id,
                            alias,
                            verdict,
                            cleaned_reason,
                            digests["proposal_digest"],
                            digests["document_digest"],
                            key,
                            request_digest,
                            now,
                        ),
                    )
                except sqlite3.IntegrityError as exc:
                    raise ConflictError(
                        "동일한 멱등키 요청이 동시에 처리되었습니다. 다시 조회하세요."
                    ) from exc
                self._insert_audit(
                    connection,
                    proposal_id,
                    "REVIEW_RECORDED",
                    alias,
                    {
                        "review_id": cursor.lastrowid,
                        "proposal_id": proposal_id,
                        "verdict": verdict,
                        "from_status": "PENDING_REVIEW",
                        "to_status": target,
                        "reviewer_alias": alias,
                        "reason": cleaned_reason,
                        "proposal_digest": digests["proposal_digest"],
                        "document_digest": digests["document_digest"],
                        "idempotency_key": key,
                        "request_digest": request_digest,
                    },
                    now,
                )
                new_review = {
                    "id": cursor.lastrowid,
                    "proposal_id": proposal_id,
                    "reviewer_alias": alias,
                    "verdict": verdict,
                    "reason": cleaned_reason,
                    "proposal_digest": digests["proposal_digest"],
                    "document_digest": digests["document_digest"],
                    "idempotency_key": key,
                    "created_at": now,
                }
        detail = self.get_proposal(proposal_id)
        detail["idempotent_replay"] = replay
        detail["review"] = replay_review if replay else new_review
        return detail

    # ------------------------------------------------------------------ evaluation reads
    def get_evaluation_run(self, run_id: str) -> dict[str, Any] | None:
        with self.db.read() as connection:
            row = connection.execute(
                "SELECT * FROM eval_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        if row is None:
            return None
        return {
            "run_id": row["run_id"],
            "manifest": _json_loads(row["manifest_json"], {}),
            "report": _json_loads(row["report_json"], {}),
            "created_at": row["created_at"],
        }

    def list_evaluation_runs(self) -> list[dict[str, Any]]:
        with self.db.read() as connection:
            rows = connection.execute(
                "SELECT run_id, created_at FROM eval_runs ORDER BY created_at DESC, run_id DESC"
            ).fetchall()
        return [{"run_id": row["run_id"], "created_at": row["created_at"]} for row in rows]

    # ------------------------------------------------------------------ audit
    @staticmethod
    def _insert_audit(
        connection: sqlite3.Connection,
        proposal_id: str | None,
        event_type: str,
        actor: str,
        payload: dict[str, Any],
        created_at: str,
    ) -> None:
        payload_json = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        connection.execute(
            """
            INSERT INTO audit_events (
                proposal_id, event_type, actor, payload_json, payload_digest, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                proposal_id,
                event_type,
                actor,
                payload_json,
                sha256_text(canonical_json(payload)),
                created_at,
            ),
        )
