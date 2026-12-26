# 원격 LLM 선택 모드 계약 (Phase 3)

- 상태: **어댑터·예산·실패 계약과 소표본 평가 runner 구현, 오프라인 테스트 완료. 실제 외부 API 호출은 수행하지 않음.**
- 이유: 실제 API 키·과금·데이터 전송 책임은 사용자 결정과 비용 승인이 필요하다. 기본 경로는 fixture이며
  테스트·평가·기본 앱 실행은 네트워크를 사용하지 않는다.

## 활성화 조건 (모두 충족해야 함)

| 환경 변수 | 의미 |
|---|---|
| `ALLOW_REMOTE_LLM=true` | 원격 모드 명시적 opt-in. 기본 false |
| `REMOTE_LLM_API_KEY` | 제공자 API 키. 환경 변수에서만 읽고 로그·DB·감사·평가 파일·응답에 저장하지 않음 |
| `REMOTE_LLM_MODEL` | 사용할 모델 ID. `REMOTE_ALLOWED_MODELS`에 있어야 함 |
| `REMOTE_ALLOWED_MODELS` | 허용 모델 목록(쉼표 구분). 기본 `gpt-4.1-mini,gpt-4o-mini` |
| `REMOTE_API_BASE` | 허용된 고정 base URL만 가능. 현재 `https://api.openai.com/v1`만 허용 |
| `REMOTE_MAX_REQUESTS_PER_RUN` | run당 최대 요청 시도 수(성공·실패·불확실·재시도 모두 포함). 1 이상 |
| `REMOTE_MAX_TOKENS_PER_REQUEST` | 요청 1건당 출력 토큰 상한. 1 이상 |
| `REMOTE_MAX_INPUT_BYTES` | system/user 메시지 본문의 UTF-8 바이트 합계 상한. 1 이상; 출력 토큰 한도와 별개 |
| `REMOTE_MAX_CONCURRENT_REQUESTS` | run 원장에서 동시에 예약된 요청 수 상한. 1 이상 |
| `REMOTE_MAX_ESTIMATED_COST_USD` | run당 최대 추정 비용(USD). 0보다 커야 함 |
| `REMOTE_TIMEOUT_SECONDS` | 요청 타임아웃(초). 0보다 커야 함 |
| `REMOTE_PRICE_INPUT_USD_PER_M` | 입력 토큰 백만 개당 단가(USD). 0보다 커야 함 |
| `REMOTE_PRICE_OUTPUT_USD_PER_M` | 출력 토큰 백만 개당 단가(USD). 0보다 커야 함 |
| `REMOTE_RUN_ID` | 예산 원장을 공유하는 run 식별자. 기본 `default` |

- 하나라도 빠지거나 잘못되면 `provider_mode="remote"` 요청은 403 `E_PROVIDER_DISABLED`로 거부된다.
- `fixture` 모드는 `ALLOW_REMOTE_LLM`과 무관하게 항상 오프라인이며 원격 예산을 쓰지 않는다.
- 가격은 실행 당일 제공자 원문으로 확인해 평가 manifest에 기록해야 한다. 이 저장소의 테스트 단가는
  합성 예시일 뿐 실제 가격 주장이 아니다.

## 안전 경계

- **임의 URL 금지:** `REMOTE_API_BASE`는 허용 목록에 있어야 하며 요청 본문에서 URL을 받지 않는다.
- **리다이렉트·프록시 금지:** 기본 transport는 `urllib` opener에 `ProxyHandler({})`와 리다이렉트 거부 핸들러를
  사용한다. 3xx 응답은 따라가지 않고 `PROVIDER_UNAVAILABLE` HOLD로 기록한다.
- **키 비노출:** Authorization 헤더는 전송에만 쓰고 응답·오류 메시지·감사 payload·DB·예산 원장에 남기지 않는다.
- **원격 제안 생성 권한:** 비용이 발생하는 `provider_mode="remote"` 제안 생성은 `X-Review-Token`(UI는 검토 토큰 입력)이 필요하다.
  교차 출처 브라우저 상태 변경 요청(`Origin`/`Sec-Fetch-Site`)은 403으로 거부한다. 이는 개별 사용자 인증·CSRF 토큰을 대체하지 않는다.
- **예산 원자 예약:** `remote_budgets` 테이블과 `BEGIN IMMEDIATE` 트랜잭션으로 요청 수와 비용을 원자적으로 예약한다.
  남은 요청이 1건일 때 동시 호출 중 1건만 외부로 나간다.
- **입력·동시 전송:** 입력 바이트 상한 초과는 예약·전송 전 `PROVIDER_INPUT_LIMIT` HOLD다. 예약된 요청 수가 동시 상한에 도달하면 `PROVIDER_CONCURRENCY_LIMIT` HOLD이며 추가 전송을 시작하지 않는다.
- **입력 토큰 보수적 예약:** 예약 비용은 요청 프롬프트 UTF-8 바이트 수를 입력 토큰 상한으로 보고 `REMOTE_MAX_TOKENS_PER_REQUEST` 출력까지
  합산한다. 실제 응답의 `usage.prompt_tokens`·`usage.completion_tokens`가 없거나 음수·비정수가 나온 경우(정수 필드 누락 포함)는
  `PROVIDER_BAD_OUTPUT` HOLD로 처리하고 예약 비용을 불확실 비용으로 보존한다.
- **불확실 비용 보존:** 예약 후 타임아웃·408·429·5xx·리다이렉트·비정상 응답은 실제 청구 여부를 알 수 없으므로 예약 비용을
  한도에서 반환하지 않고 `uncertain_requests`·`uncertain_cost_micros`로 남긴다. 재시도도 새로 예약하며 한도를 소비한다.
  예약 실패 시 외부 호출 없이 `PROVIDER_BUDGET_EXCEEDED` HOLD를 만든다.
- 예약 이후 실패한 제안의 `cost_accounting.status=uncertain`과 `accounted_cost_usd`는 원장이 보존한 예산 반영액이다. 실제 청구 금액으로 확정한 값이 아니다. 호출 전 차단은 `status=not_sent`와 0으로 표시한다.
- **정산 한도 강제:** 실제 정산 비용이 남은 비용 한도를 넘으면 PENDING_REVIEW로 커밋하지 않고, 예약을 불확실로 전환하며 실제 비용을
  `uncertain_cost_micros`에 기록해 과소 보고하지 않은 채 `PROVIDER_BUDGET_EXCEEDED` HOLD를 만든다. 이후 예약은 한도 초과로 거부된다.
- **실패의 HOLD 처리:** `PROVIDER_TIMEOUT`, `PROVIDER_RATE_LIMITED`, `PROVIDER_UNAVAILABLE`,
  `PROVIDER_BAD_OUTPUT`, `PROVIDER_BUDGET_EXCEEDED` 사유로 제안을 HOLD로 저장한다. 조용한 fixture fallback은 없다.
- **원격 출력도 게이트 통과 필수:** 원격 응답의 문장·항목 판정도 같은 span·버전·충돌·메타데이터 게이트를 통과해야
  `PENDING_REVIEW`가 된다.

## 실행하지 않은 것 (미검증)

- 원격 소표본 runner(`python -m app.evaluate_remote`)는 잠긴 eval 질문 ID만 선택해 별도 `provider_mode=remote` run·원시 사례·예산 snapshot을 기록한다. 최소 사례 수 미달의 품질 관문은 N/A다. 실제 제공자 응답과 모델 품질은 아직 검증되지 않았다.
- 로컬 실행에는 Git에서 제외된 `.env`를 준비해 `--env-file .env`로 명시적으로 읽을 수 있다. 파일은 허용된 `KEY=VALUE` 변수만 읽고 셸 코드로 실행하지 않는다. API 키는 채팅·커밋·보고서에 넣지 않는다.

- 실제 제공자 API 소수 호출로 구조화 응답·429/5xx·타임아웃·비정상 출력을 확인하는 작업은 **수행하지 않았다**.
  오프라인 테스트는 주입한 transport로 같은 계약을 검증한다.
- 따라서 "실제 LLM 연결 검증 완료"라고 주장하지 않는다. 실제 호출은 사용자가 키·예산·데이터 전송 책임을
  승인한 뒤 별도 run으로 수행하고 그 결과를 `docs/reviews/`와 평가 run에 기록해야 한다.
