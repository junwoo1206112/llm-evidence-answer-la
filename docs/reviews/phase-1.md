# Phase 1 — 결정론적 MVP (FastAPI·SQLite·fixture provider·게이트·판정)

- 날짜: 2026-12-26
- 상태: **완료(로컬 검증)**
- 범위: SQLite 스키마, 합성 자료 적재, 키워드 후보 검색, fixture provider, 근거·버전·하위 질문·정책 충돌 게이트,
  제안/판정/감사 API, 로컬 검토 권한, digest 결속, 멱등키, 동시 판정·감사 실패 원자성
- 증거: `app/db.py`, `app/services/{gate,retrieval,review,digests}.py`, `app/services/providers/`,
  `app/api/routes.py`, `app/main.py`, `tests/test_gate.py`, `tests/test_api.py`, `tests/test_review_atomicity.py`

## A/B/C 교차 검토 반영

| 관점 | 지적 | 반영 |
|---|---|---|
| A. 제품 | `HOLD`의 검토 동작과 일부 지원 질문의 최종 상태가 불명확 | 하위 항목 하나라도 `UNSUPPORTED`/`UNCERTAIN`이거나 판정이 빠지면 제안 전체 `HOLD`. 이유마다 `subquestion_id`를 남겨 Phase 2 화면에서 항목별 표시 가능 |
| B. 서버·보안 | 별칭만으로 승인 위험, 동시 판정·감사 실패·멱등키·digest 결속 규칙 필요 | `X-Review-Token` 로컬 권한 필수(`reviewer_alias`는 표시용). `BEGIN IMMEDIATE` 트랜잭션에 상태 변경·검토·감사 쓰기를 묶고, 감사 insert 실패 시 롤백. `(proposal_id, idempotency_key)` 유니크 + 요청 digest로 같은 키·같은 본문은 재생, 다른 본문은 409. 제안·질문·문서 변경 시 digest 불일치로 409. `audit_events`·`reviews` UPDATE/DELETE 트리거 차단 |
| C. QA·평가 | 게이트가 gold와 같은 판정을 내는지, 검색 미스가 0건인지 확인 필요 | gold 32건 전부에 대해 상태와 사유 코드 집합 일치 테스트, 검색 미스 Q-14/Q-30 후보 0건 테스트, 동시 판정 1승 1충돌 및 감사 실패 롤백 테스트 |

## API와 상태 계약

- `GET /health` — 정상 200, DB 오류 503
- `POST /questions`, `GET /questions`, `GET /questions/{id}`, `GET /questions/{id}/candidates`
- `POST /questions/{id}/proposals` — 기본 `fixture`. 원격 모드는 기본 비활성(403 `E_PROVIDER_DISABLED`)
- `GET /proposals/{id}`, `GET /proposals/{id}/events`
- `POST /proposals/{id}/reviews` — 헤더 `X-Review-Token`, 본문 `verdict`, `reviewer_alias`, `reason`,
  `proposal_digest`, `idempotency_key`
- `GET /documents`, `GET /documents/{id}`
- 오류 본문은 항상 `{"error": {"code", "message", "details?"}}`

## 게이트 사유 코드

`MISSING_SUBQUESTION`, `UNSUPPORTED_SUBQUESTION`, `UNCERTAIN_SUBQUESTION`, `NO_GROUNDED_SENTENCE`,
`UNKNOWN_SUBQUESTION`, `DOCUMENT_NOT_FOUND`, `DOCUMENT_VERSION_MISMATCH`, `INVALID_SPAN`,
`UNCERTAIN_CONTEXT`, `SUPERSEDED_DOCUMENT`, `POLICY_CONFLICT`, `INVALID_PROPOSAL_FORMAT`, `INVALID_SENTENCE`.
원격 제공자 실패 코드는 Phase 3에서 추가한다.

## 실행 증거

| 검증 | 결과 |
|---|---|
| `python -m pytest -q` | 68 passed (`test_dataset` 6, `test_contracts` 6, `test_gate` 36, `test_api` 17, `test_review_atomicity` 3) |
| gold 32건 게이트 대조 | 32/32 상태·사유 코드 집합 일치 |
| 검색 미스 | Q-14, Q-30 후보 0건 |
| 동시 판정 | 서로 다른 승인/반려 동시 요청 중 1건만 성공, 1건 409 |
| 감사 실패 | `REVIEW_RECORDED` 감사 insert 실패 시 상태 변경·검토 저장 롤백 |

## 남은 위험 / Phase 2 이후

- 화면은 아직 최소 라우터뿐이다. Phase 2에서 문장↔출처 범위, 전후 문단, 항목별 사유, 감사 화면을 구현한다.
- fixture 결과는 게이트·계약 검증이며 LLM 품질이 아니다.
- 원격 provider·예산 예약은 Phase 3에서 구현한다.
