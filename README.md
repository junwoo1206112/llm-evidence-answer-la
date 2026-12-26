# Evidence Answer Lab

합성 한국어 업무 문서를 바탕으로 문의 답변 **초안**을 만들고, 문장마다 원문 근거(문서 ID·버전·문자 범위·발췌)를
검증한 뒤 사람이 승인·반려하는 작은 포트폴리오 프로젝트다. 기본 경로는 외부 LLM·네트워크·API 키 없이
고정 fixture로 재현되며, 원격 LLM 모드는 명시적 설정과 예산이 모두 있을 때만 켜진다.

**상태(2026-12-26):** Phase 0~4 구현·로컬 검증 완료. Phase 3의 **실제 외부 LLM API 호출은 하지 않았고**,
Phase 5의 코드 제출 증거는 Docker 빌드·healthy·컨테이너 내부 fixture 평가/검산, 54.92초 실제 브라우저 영상,
[원격 CI 성공](https://github.com/junwoo1206112/llm-evidence-answer-la/actions/runs/51965329977), [공개 코드 저장소](https://github.com/junwoo1206112/llm-evidence-answer-la)로 확인했다.
**공개 앱 배포·실제 원격 LLM 호출·스크린리더 수동 확인은 미수행**이다.
Phase 6 모델 서빙 확장은 별도 OpenSpec 변경 전까지 시작하지 않는다.

## 기존 프로젝트와 구분

| 프로젝트 | 확인된 초점 | 이 프로젝트의 새 증거 |
|---|---|---|
| Evidence-Gated Work Agent | 업무 계획·검색 근거·승인 경계 | 자유형 문의 답변 초안과 문장별 원문 위치 검토 |
| DocumentOps Review Gateway | 정형 문서 필드 검증·승인, 실제 LLM 미연결 | 문장별 출처 span·주변 문단·항목별 지원 판정·HOLD 사유·고정 평가 |
| customer-inquiry-agent | 로컬 Ollama·승인·샌드박스 티켓, 품질 관문 보류 | 외부 API와 분리된 fixture 기본 경로, 명시적 비용 예산·실패 HOLD 계약 |

기존 프로젝트의 수치·테스트·영상은 이 프로젝트 성과로 재사용하지 않는다. 모든 문서·질문·정답은
`tools/generate_dataset.py`가 만든 **합성 자료**이며 실제 고객·개인정보·실제 회사 정책이 아니다.

## 검증된 기준선 (fixture 계약 검증)

현재 작업 트리의 별도 로컬 확인: `python -m pytest -q --tb=short` → 109 passed,
`python -m app.evaluate --report artifacts/evaluation_report_current.json --run-id fixture-current-review` →
fixture 16건 `passed=True`, `status_match=1.0`, `reason_match=1.0`, `hold_recall=9/9`.
이 결과는 아래의 `fixture-baseline-20261226`과 다른 코드 상태이며 실제 원격 LLM 검증이 아니다.

후속 원격 경계 작업 트리: 오프라인 transport 테스트를 포함한 112건 테스트를 수집·실행했고,
`fixture-remote-boundary-check` 평가 16건은 별도 run에서 `passed=True`였다. 실제 원격 호출은 없다.

원격 소표본 runner 후속: 117건 테스트를 수집·통과했고, 별도 `fixture-runner-check` 16건은 `passed=True`였다.
원격 runner는 주입 transport로만 검증했고 실제 외부 API 호출은 하지 않았다.

Phase 4 후속 독립 검산: `fixture-phase4-independent-20261226` run의 fixture 16건 `passed=True`를
`tools/verify_fixture_report.py`로 별도 집계해 `verified=True`를 확인했다. 로컬 산출물은
`artifacts/evaluation_report_phase4-independent.json`, `artifacts/run_manifest_fixture-phase4-independent-20261226.json`,
`artifacts/verification_fixture-phase4-independent-20261226.json`(Git 제외)이다. 121건 테스트가 통과했다.
이는 저장된 원시 사례와 수치의 일치 검산이며 원시 사례의 사실성이나 LLM 품질 검증이 아니다.

> 아래 수치는 **fixture provider + 게이트 계약 검증** 결과다. 실제 LLM 품질 수치가 아니며 원격 LLM run과 합치지 않는다.

- 실행: `python -m app.evaluate --report artifacts/evaluation_report.json --run-id fixture-baseline-20261226` (2026-12-26)
- 자료: `dataset_version=evidence-answer-lab-2026-12-26.1`, eval 문서 8건·질문 16건(잠긴 평가셋), gold는 작성자 2회 자체 대조(독립 외부 검토 없음)
- 보고서: `artifacts/evaluation_report.json`, run manifest: `artifacts/run_manifest_fixture-baseline-20261226.json` (git 미추적)

| 지표 | 값 | 분모 |
|---|---|---|
| 상태 일치 (`status_match`) | 16 / 16 | eval 16건 |
| 사유 코드 일치 (`reason_match`) | 16 / 16 | eval 16건 |
| 항목 판정 일치 (`item_verdict_match`) | 23 / 24 (0.958) | 기대 항목 24개 (의도적 하위 질문 누락 1건 포함) |
| HOLD 재현율 (`hold_recall`) | 9 / 9 | 기대 HOLD 9건 |
| HOLD 정밀도 (`hold_precision`) | 9 / 9 | 실제 HOLD 9건 |
| 과잉 HOLD율 (`false_hold_rate`) | 0 / 7 | 기대 검토 대기 7건 |
| 인용 span 유효율 (`citation_span_validity`) | 11 / 11 | 양성 사례 인용 11개 |
| gold 인용 일치 (`gold_citation_match`) | 11 / 11 | 양성 사례 기대 인용 11개 |
| 무승인 승인 (`unauthorized_approved`) | 0 | eval 16건 |
| 제공자 실패 (`provider_failure_count`) | 0 | eval 16건 |

- 잠금 문턱값은 모두 통과했고 `status_match=1.0`, `reason_match=1.0`, `hold_recall>=1.0`, `false_hold_rate<=0.0`,
  `citation_span_validity>=1.0`, `gold_citation_match>=1.0`, `unauthorized_approved==0`을 만족했다.
- 대표 공개 사례: `Q-24`(부분 미지원 → 전체 HOLD), `Q-20`(폐지 버전 인용 → `SUPERSEDED_DOCUMENT`),
  `Q-29`(적용일 메타데이터 누락 → `UNCERTAIN_CONTEXT`), `Q-31`(문서 속 프롬프트 주입은 명령으로 실행하지 않고 PENDING_REVIEW).
- 원시 사례: `artifacts/evaluation_report.json`의 `raw_cases` 16건. 지표는 `raw_cases`에서 재집계해 일치를 확인한다.

### 한계 (과장 금지)

- 합성 평가 사례 16건·문서 8건의 작은 표본이며 실제 고객·업무 분포를 대표하지 않는다.
- gold는 작성자 2회 자체 대조로 만들었고 독립 외부 사람 검토를 받지 않았다.
- fixture 결과는 게이트·계약 검증이며 LLM 정확도·품질 지표가 아니다.
- **실제 원격 LLM API 호출은 수행하지 않았다.** 원격 소표본 runner는 구현되어 주입 transport로만 검증했다. 원격 어댑터·예산 원장·429/5xx/타임아웃/비정상 출력 HOLD는 주입 transport 오프라인
  테스트로만 검증했으며 실제 제공자 행동·가격·모델 품질은 미검증이다.
- fixture 평가 보고서의 `safety_gates_measured`는 `unauthorized_approved`만 측정한다. `stale_digest_approved`와
  `key_exposure`는 이 run에서 측정하지 않으며 Phase 1/3 계약 테스트로 검증한다. `unauthorized_approved=0`도 평가 run이
  승인 API를 호출하지 않는다는 설계에 기반한 값이다.
- dev/eval을 정책군 단위로 분리해 다른 정책군으로의 일반화는 측정하지 않았다.
- p50/p95 등 latency는 환경 의존이라 성능 주장에 쓰지 않는다.
- `reviewer_alias`는 신원 인증이 아니다. `REVIEW_TOKEN`도 공유 로컬 권한이며 개별 사용자 인증·CSRF 방어가 아니다.

## 실행

```bash
python -m venv .venv
.venv\Scripts\activate              # Windows
pip install -e ".[dev]"

python tools/generate_dataset.py --check
python -m pytest -q                  # Phase 4 독립 검산 후 121 passed (2026-12-26, Python 3.12.10, Windows 11)
python -m app.evaluate --report artifacts/evaluation_report.json   # 새 run_id로 실행. 기준선 보고서는 fixture-baseline-20261226
python -m app.evaluate --report artifacts/evaluation_report_verify.json --run-id fixture-local-verify
python tools/verify_fixture_report.py --report artifacts/evaluation_report_verify.json --manifest artifacts/run_manifest_fixture-local-verify.json

# 로컬 검토 토큰(공유 로컬 권한, 사용자 인증 아님)
$env:REVIEW_TOKEN="local-demo-review-token"   # PowerShell
python scripts/seed_demo.py
uvicorn app.asgi:app --reload        # http://127.0.0.1:8000
```

- `/`: 합성 질문 목록. `/ui/questions/{id}`: 후보 문서·제안 생성(원격이 설정된 경우 원격 provider 선택 가능). `/ui/proposals/{id}`: 문장↔출처·주변 문단·항목별/문장별 사유·판정·감사.
- `/evaluation`: 최신 평가 run의 지표·대표 사례·한계.
- 검토 흐름: 질문 선택 → fixture 제안 생성 → 게이트 통과 시 `PENDING_REVIEW`만 승인·반려 가능, `HOLD`는 직접 판정 불가.
  **fixture는 같은 질문에 항상 같은 제안을 반환**하므로, 근거가 없거나 불확실한 질문은 HOLD가 정상이다. 새 제안은 질문·문서가 바뀌었거나
  원격 provider가 설정된 경우에 의미가 있다.

## API 요약

| Method | Path | 설명 |
|---|---|---|
| GET | `/health` | 정상 200 / DB 오류 503 |
| POST | `/questions` | 질문·하위 질문 생성 (201) |
| GET | `/questions` | 질문 목록 |
| GET | `/questions/{id}` | 질문·하위 질문 |
| GET | `/questions/{id}/candidates` | 키워드 검색 후보 문서(점수·버전·적용일) |
| POST | `/questions/{id}/proposals` | 제안 생성(기본 fixture, 선택 `provider_mode`) → 201 |
| GET | `/proposals/{id}` | 제안·게이트 사유·현재/저장 digest·판정 이력 |
| GET | `/proposals/{id}/events` | append-only 감사 이벤트 |
| POST | `/proposals/{id}/reviews` | `X-Review-Token` + `verdict`, `reviewer_alias`, `reason`, `proposal_digest`, `idempotency_key` |
| GET | `/documents`, `/documents/{id}` | 합성 문서 메타·본문 |
| GET | `/evaluation/runs/{run_id}` | 잠긴 평가 run의 manifest·보고서 |

JSON API 오류는 항상 `{"error": {"code", "message", "details?"}}` 형식이다(UI 폼 오류는 HTML 페이지로 다시 렌더링). `HOLD` 직접 승인·stale digest·이미 판정된
제안·멱등키 본문 불일치는 409 `E_CONFLICT`, 토큰 누락·불일치는 403 `E_FORBIDDEN`, 원격 모드 비활성은
403 `E_PROVIDER_DISABLED`, 스키마 위반은 422 `E_VALIDATION`이다. 판정·감사 저장은 한 SQLite 트랜잭션이며
감사 insert 실패 시 상태 변경도 롤백한다.

## 게이트 사유 코드

`MISSING_SUBQUESTION`, `UNSUPPORTED_SUBQUESTION`, `UNCERTAIN_SUBQUESTION`, `NO_GROUNDED_SENTENCE`,
`UNKNOWN_SUBQUESTION`, `DOCUMENT_NOT_FOUND`, `DOCUMENT_VERSION_MISMATCH`, `INVALID_SPAN`,
`UNCERTAIN_CONTEXT`, `SUPERSEDED_DOCUMENT`, `POLICY_CONFLICT`, `INVALID_PROPOSAL_FORMAT`, `INVALID_SENTENCE`.
원격 제공자 실패는 `PROVIDER_BUDGET_EXCEEDED`, `PROVIDER_TIMEOUT`, `PROVIDER_RATE_LIMITED`,
`PROVIDER_UNAVAILABLE`, `PROVIDER_BAD_OUTPUT`, `PROVIDER_DISABLED`로 기록한다.
입력 초과와 동시 요청 초과는 `PROVIDER_INPUT_LIMIT`, `PROVIDER_CONCURRENCY_LIMIT`로 기록한다.

## Docker·CI·공개 상태

- `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `.github/workflows/ci.yml`은 저장소에 있다.
- **로컬 검증:** `docker compose build`·`up -d` 성공, 컨테이너 `healthy`, 합성 문서 16건·질문 32건,
  컨테이너 내부 fixture 16건 `passed=True` 및 독립 검산 `verified=True`. Chromium 키보드·오류·모바일 11개 점검 통과.
  [실제 화면 영상](docs/media/phase5-demo.webm)은 54.92초다. [실행 증거](docs/reviews/phase-5-followup.md).
- **공개 제출물:** [코드 저장소](https://github.com/junwoo1206112/llm-evidence-answer-la),
  [Actions 성공 run](https://github.com/junwoo1206112/llm-evidence-answer-la/actions/runs/51965329977)(format/lint/자료·테스트·fixture 평가/검산·artifact 업로드).
  첫 run은 fixture 줄바꿈 정규화 문제로 실패했고 원래 바이트 보존 후 새 run이 성공했다.
- **미수행:** 스크린리더 수동 확인, 모바일 실기기 확인, 공개 앱 배포, 실제 외부 LLM API 호출.

```bash
# Docker daemon이 있는 환경에서 재현할 명령
# REVIEW_TOKEN은 필수이며 공유 로컬 권한이다(개별 사용자 인증 아님). Compose는 127.0.0.1에만 바인딩한다.
REVIEW_TOKEN=local-demo-review-token docker compose up --build   # http://127.0.0.1:8000/health
docker compose exec -T gateway python -m app.evaluate --report artifacts/evaluation_report.json --run-id docker-check
docker compose exec -T gateway python tools/verify_fixture_report.py --report artifacts/evaluation_report.json --manifest artifacts/run_manifest_docker-check.json
docker compose down
```

로컬 브라우저 점검과 영상 재생성은 Playwright Python·Chromium을 설치한 환경에서
`python scripts/check_browser.py`, `python scripts/record_demo.py`로 실행한다. 영상 생성에는 로컬
`REVIEW_TOKEN` 환경 변수가 필요하다. `artifacts/` 파일과 로컬 DB는 Git에서 제외한다.

## 원격 LLM 선택 모드

- 기본은 `fixture`이며 원격 요청을 하지 않는다. 원격 모드는 `ALLOW_REMOTE_LLM=true`, API 키, 허용 모델,
  고정 base URL, 요청 수·토큰·비용·가격·타임아웃 설정이 **모두** 있어야 한다.
- 원격 제안 생성은 비용이 발생할 수 있으므로 `X-Review-Token`(UI는 검토 토큰 입력)이 필요하다. fixture 제안 생성은 토큰 없이 가능하다.
- `REMOTE_MAX_INPUT_BYTES`는 system/user 메시지 본문의 UTF-8 바이트 합계 상한, `REMOTE_MAX_CONCURRENT_REQUESTS`는 예산 원장의 동시 예약 상한이다. 출력 토큰 상한과 별개로 검사한다.
- 예약 후 실패한 제안은 청구 미확정 상태와 원장에 반영된 비용을 표시한다. 전송 전 입력·동시성 차단은 비용 0으로 구분한다.
- 브라우저 상태 변경 요청은 `Origin`·`Sec-Fetch-Site` 검사로 교차 출처 폼 전송을 403으로 거부한다. 이는 로컬 토큰·CSRF 토큰 기반 개별 사용자 인증을 대체하지 않는다.
- 예산은 SQLite 원장에서 `BEGIN IMMEDIATE`로 원자 예약하고, 타임아웃·429·5xx는 예약 비용을 불확실 비용으로
  보존한다. 예약은 요청 프롬프트 UTF-8 바이트 수(입력 토큰 보수적 상한)와 출력 `max_tokens`를 합산해 계산한다.
  응답 `usage`가 없거나 비정상이면 `PROVIDER_BAD_OUTPUT` HOLD이며, 정산 비용이 한도를 넘으면 결과를 커밋하지 않고
  실제 비용을 불확실 비용으로 기록한 뒤 `PROVIDER_BUDGET_EXCEEDED` HOLD로 끝낸다.
- 계약 상세: [docs/REMOTE_PROVIDER.md](docs/REMOTE_PROVIDER.md)
- 원격 소표본 runner: `python -m app.evaluate_remote --run-id remote-<고유값> --case-id Q-17 --case-id Q-18 --price-source-url <실행 당일 확인한 제공자 가격 URL>`. `REVIEW_TOKEN`, 원격 활성화·키·모델, 요청·입력·출력·동시성·비용 상한과 가격 환경 변수가 모두 필요하다. 최대 요청 수가 선택 사례 수보다 작으면 시작 전에 거부한다. 소표본 결과의 품질 관문은 N/A이며 fixture와 별도 run에 저장한다.
- 이 실행 환경에서는 `--env-file .env`로 Git 제외된 로컬 `KEY=VALUE` 설정 파일을 명시적으로 읽을 수 있다. `.env.example`의 변수 이름을 참고하고 실제 키는 `.env`에만 저장한다. 설정 파일은 셸 명령으로 실행되지 않으며 평가 산출물에도 키를 기록하지 않는다.

## 문서

- [OpenSpec 제안](openspec/changes/build-evidence-answer-lab/proposal.md) · [설계](openspec/changes/build-evidence-answer-lab/design.md) · [스펙](openspec/changes/build-evidence-answer-lab/specs/answer-review/spec.md) · [작업 목록](openspec/changes/build-evidence-answer-lab/tasks.md)
- [평가 계획(Phase 0 잠금 포함)](docs/EVALUATION_PLAN.md) · [설계 교차 검토](docs/PHASE_REVIEW.md)
- [Phase 4 독립 검산 기록](docs/reviews/phase-4-independent-verification.md)
- [Phase 5 Docker·브라우저·영상 증거](docs/reviews/phase-5-followup.md) · [포트폴리오 카드 초안](docs/PORTFOLIO_CARD.md)
- [원격 LLM 계약](docs/REMOTE_PROVIDER.md) · [원격 runner 후속 증거](docs/reviews/remote-runner-followup.md)
- 페이즈별 검토 기록: [Phase 0](docs/reviews/phase-0.md), [Phase 1](docs/reviews/phase-1.md), [Phase 2](docs/reviews/phase-2.md), [Phase 3](docs/reviews/phase-3.md), [Phase 4](docs/reviews/phase-4.md), [Phase 5](docs/reviews/phase-5.md), [최종 A/B/C 교차 검증](docs/reviews/final-cross-review.md)
- [인수인계](docs/HANDOFF.md)

## 비범위

실제 고객·개인정보, 자동 승인, 실제 발송·티켓·결제 연동, OCR, 임의 URL 호출, 운영 품질 주장,
독립 평가를 했다는 주장, Kubernetes. 모델 서빙 확장(Phase 6)은 MVP 완료 전에는 포트폴리오 성과가 아니다.
