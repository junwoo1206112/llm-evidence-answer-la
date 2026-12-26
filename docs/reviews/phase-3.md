# Phase 3 — 원격 LLM 선택 모드 계약·예산·실패 처리

- 날짜: 2026-12-26
- 상태: **어댑터·예산·실패 계약 구현 및 오프라인 테스트 완료. 실제 외부 API 호출은 미수행(미검증).**
- 범위: `RemoteProvider`, 허용 모델·base URL·환경 변수 계약, 요청/토큰/비용 예산 원장, 동시 예약, 타임아웃 불확실 비용,
  재시도 별도 예약, 429/5xx/리다이렉트/비정상 JSON/빈 답변 HOLD, 키 비노출, 원격 출력도 기존 게이트 통과
- 증거: `app/services/providers/remote.py`, `app/services/budget.py`, `docs/REMOTE_PROVIDER.md`, `.env.example`,
  `tests/test_remote_provider.py` (17 tests)

## A/B/C 교차 검토 반영

| 관점 | 지적 | 반영 |
|---|---|---|
| A. 제품 | 원격 모드가 기본 경로를 오염시키거나 조용히 fallback하면 안 됨 | 기본 provider는 `fixture`, 원격은 `ALLOW_REMOTE_LLM=true` + 키 + 허용 모델 + 요청/토큰/비용 예산 전부 필요. 실패는 조용한 fallback 없이 HOLD+사유 코드 |
| B. 보안·운영 | 임의 base URL·리다이렉트·프록시, 키 노출, 비용 경합 | 허용 base URL 고정, 기본 transport `ProxyHandler({})` + 리다이렉트 거부, 키는 Authorization 헤더에만 사용하고 응답·감사·DB·테스트에서 비노출 검증, `BEGIN IMMEDIATE` 예산 원장, 타임아웃/429/5xx는 예약 비용을 불확실 비용으로 보존, 재시도 별도 예약 |
| C. QA·평가 | fixture와 원격 run을 섞지 말고 실패 원인을 구분해야 함 | `provider_mode`·`model_id`·`model_version`·토큰·비용·지연을 제안에 분리 저장. 테스트는 주입 transport로 429/5xx/302/타임아웃/비정상 JSON/빈 답변/예산 초과/동시 1건 예약/키 비노출을 검증. **실제 API 소수 호출은 키·승인 부재로 미수행임을 명시** |

## 환경 변수 계약

전체 표는 `docs/REMOTE_PROVIDER.md`, 예시는 `.env.example` 참조. 핵심:

- `ALLOW_REMOTE_LLM`, `REMOTE_LLM_API_KEY`, `REMOTE_LLM_MODEL`, `REMOTE_ALLOWED_MODELS`,
  `REMOTE_API_BASE`(현재 `https://api.openai.com/v1`만 허용), `REMOTE_MAX_REQUESTS_PER_RUN`,
  `REMOTE_MAX_TOKENS_PER_REQUEST`, `REMOTE_MAX_ESTIMATED_COST_USD`, `REMOTE_TIMEOUT_SECONDS`,
  `REMOTE_PRICE_INPUT_USD_PER_M`, `REMOTE_PRICE_OUTPUT_USD_PER_M`, `REMOTE_RUN_ID`
- 하나라도 없거나 잘못되면 원격 제안 요청은 403 `E_PROVIDER_DISABLED`
- 키·토큰 단가는 테스트용 합성 값이며 실제 가격은 실행 당일 제공자 원문으로 확인해야 함

## 원격 실패 → HOLD 사유

| 상황 | 코드 |
|---|---|
| 요청/비용 예산 부족(외부 호출 없음) | `PROVIDER_BUDGET_EXCEEDED` |
| 타임아웃(클라이언트 또는 408) | `PROVIDER_TIMEOUT` |
| 429 | `PROVIDER_RATE_LIMITED` |
| 5xx, 연결 실패, 3xx 리다이렉트 | `PROVIDER_UNAVAILABLE` |
| 200이지만 JSON 아님/구조 누락/빈 답변/기타 4xx | `PROVIDER_BAD_OUTPUT` |

모든 실패는 제안 레코드(`HOLD`)와 감사 이벤트로 남으며, 실패 전 예약 비용은 한도에서 반환하지 않는다.

## 실행 증거

| 검증 | 결과 |
|---|---|
| `python -m pytest -q` | 94 passed (`test_remote_provider.py` 17개 포함) |
| 원격 성공(주입 transport) | PENDING_REVIEW, 토큰 100/50, 비용 0.0002 USD, 요청 1건, 키가 응답·감사·DB dump에 없음 |
| 실패 매핑 | 429/5xx/302/비정상 JSON/빈 답변/400 → 각 HOLD 코드, 불확실 비용 보존 |
| 동시 예약 | 요청 1건 예산에 8스레드 예약 시 1건만 성공, 7건 거부 |
| 동시 원격 호출 | 요청 1건 예산에서 2스레드 호출 시 외부 전송 1회, 다른 1건은 `PROVIDER_BUDGET_EXCEEDED` HOLD |
| 재시도·불확실 비용 | 타임아웃 예약 비용이 한도에 남아 재시도는 별도 예약을 소비하고, 예산 소진 시 호출 없이 거부 |
| 원격 출력 게이트 | 원격 응답도 `INVALID_SPAN` 등 기존 게이트에서 HOLD |

## 미검증 / 남은 위험

- **실제 외부 LLM API 소수 호출은 하지 않았다.** 구조화 응답·429/5xx·타임아웃·비정상 출력의 실제 제공자 행동은
  주입 transport 테스트로만 검증했다. `tasks.md` Phase 3 두 번째 항목은 미완료로 둔다.
- 기본 transport의 실제 네트워크·프록시·리다이렉트 차단은 코드 경로 검토 수준이며 실제 외부 호출로 검증하지 않았다.
- 운영 환경의 제공자 가격·토큰 계산·모델 버전 문자열은 실제 호출 전에 제공자 문서로 확인해야 한다.
- fixture와 원격 제안은 `provider_mode`로 분리 저장되며, 평가 run도 Phase 4에서 모드별로 분리한다.
