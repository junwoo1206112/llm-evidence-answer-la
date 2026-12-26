# 단계별 작업 목록

체크 표시 규칙: 실제 산출물·실행 명령·날짜·증거 경로가 있을 때만 `[x]`로 바꾼다. 현재 **Phase 0~4 로컬 구현·검증 완료**, Phase 5의 Docker·로컬 브라우저·공개 영상·공개 코드 저장소·원격 CI 증거를 확인했다. 실제 원격 LLM API 호출·Phase 2 스크린리더 수동 확인·공개 앱 배포는 미수행, Phase 6은 미시작이다. 상세는 각 항목의 괄호와 `docs/reviews/phase-*.md`를 따른다.

## Phase 0 — 자료·기준

- [x] 합성 문서 12~20건과 질문 24~36건 작성. 실제 이름·연락처·계약 내용 없음 확인. (`fixtures/documents.json` 16건, `fixtures/questions.json` 32건, `tests/test_dataset.py`, `docs/reviews/phase-0.md`)
- [x] 질문별 정답, 기대 출처 span, 지원/미지원/상충/HOLD 사유를 두 번 검토해 gold 파일로 고정. (`fixtures/gold.json` 자체 검토 2회, `docs/reviews/phase-0.md`)
- [x] 개발셋/평가셋 분리, SHA-256과 정책 버전 기록. 동일 질문·문장 복제 탐지. (`fixtures/manifest.json`, `fixtures/split_check.json`, `tests/test_dataset.py`)
- [x] 문서·정책군 단위로 개발셋/평가셋을 나누고 유사 질문 누출을 수기 점검. 항목별 gold에 적용 조건·주변 문단·허용 출처·불일치 조정 기록. (`docs/reviews/phase-0.md`, `fixtures/gold.json`)
- [x] 잠긴 평가 실행 전 지표 단위·분모·실패 처리·최소 사례 수·품질 관문을 확정하고 manifest 해시 기록. (`fixtures/eval_lock.json`, `docs/EVALUATION_PLAN.md` Phase 0 잠금 기록)
- [x] 최소 API·상태 전이·실패 코드를 먼저 테스트 가능한 계약으로 확정. (`app/domain.py`, `tests/test_contracts.py`)

## Phase 1 — 결정론적 MVP

- [x] FastAPI·SQLite 마이그레이션·fixture provider 구현. (`app/db.py`, `app/services/providers/fixture.py`, `docs/reviews/phase-1.md`)
- [x] span·버전·질문 항목·충돌·중복 요청 검사와 HTTP 테스트. (`app/services/gate.py`, `tests/test_gate.py`, `tests/test_api.py`)
- [x] 질문/문서/제안 변경 후 승인 거절, HOLD 직접 승인 거절. (`tests/test_api.py::test_digest_mismatch_after_question_or_document_change_is_rejected`, `test_hold_proposal_cannot_be_approved_or_rejected_directly`)
- [x] 일부 항목 미지원/불확실이면 전체 HOLD, 항목별 이유 표시. 동시 판정·멱등키 본문 충돌·감사 쓰기 실패 시 원자성 테스트. (`tests/test_api.py`, `tests/test_review_atomicity.py`)
- [x] 합성 질문 목록·검색 후보 조회 흐름과 로컬 검토 권한 검사. 별칭만으로 승인할 수 없는지 테스트. (`tests/test_api.py::test_approval_requires_local_review_token_and_reason`, `test_candidates_are_ranked_and_retrieval_misses_are_empty`)

## Phase 2 — 검토 화면

- [x] 질문 항목, 답변 문장, 전후 문단과 출처를 나란히 표시. (`app/templates/proposal.html`, `tests/test_ui.py::test_question_page_shows_candidates_and_creates_proposal`)
- [x] 검토자·사유 필수, 승인/반려, 사건 순서 감사 화면. (`tests/test_ui.py::test_ui_review_flow_requires_token_and_records_audit`)
- [x] HOLD 사유와 새 제안 경로, 문장↔출처 범위·전후 문단·문서 버전/적용일·상충 사유 표시. 별칭의 신원 한계 표시. (`tests/test_ui.py::test_hold_proposal_page_shows_item_reasons_and_no_review_form`, `test_digest_mismatch_and_span_mismatch_are_visible`)
- [ ] 키보드·모바일 화면과 오류 메시지 확인. 별칭 인증의 한계 표시. (Playwright Chromium 실제 브라우저에서 키보드·390px 모바일·오류·HOLD 화면 11개 점검 통과. 스크린리더 수동 확인과 모바일 실기기 확인은 미수행 — `docs/reviews/phase-5-followup.md`)

## Phase 3 — 원격 LLM 선택 모드

- [x] 허용 제공자/모델과 환경 변수 계약, 요청·토큰·비용 상한을 문서화. (`docs/REMOTE_PROVIDER.md`, `.env.example`, `app/config.py`, `docs/reviews/phase-3.md`)
- [ ] 실제 API 소수 호출로 구조화 응답, 한도, 429/5xx, 타임아웃, 비정상 출력 확인. (**미수행**: 실제 API 키·과금·데이터 전송 승인 없음. 오프라인 주입 transport 테스트만 완료 — `docs/reviews/phase-3.md`)
- [x] API 키·개인정보가 로그/DB/평가 산출물에 없는지 검사. fixture/원격 제안은 `provider_mode`로 분리 저장. (`tests/test_remote_provider.py::test_remote_success_records_usage_cost_and_keeps_key_out_of_storage` 확인 완료. 단, **원격 평가 run runner·분리는 미구현**이며 평가는 fixture 전용 — `docs/reviews/phase-3.md`)
- [x] 동시 원격 요청의 요청 수·비용 예약, 타임아웃의 불확실 비용, 재시도 별도 예약을 테스트. (`tests/test_remote_provider.py::test_budget_ledger_concurrent_reservation_allows_only_one`, `test_uncertain_cost_and_retry_are_reserved_separately`, `test_budget_ledger_rejects_commit_over_budget_and_keeps_uncertain`, `test_concurrent_remote_requests_share_single_request_budget`)

## Phase 3-후속 — 원격 평가 run (미완료)

- [x] 입력 크기 상한·동시 전송 슬롯을 구현하고 오프라인 transport 테스트로 검증. 출력 토큰 상한과 구분해 기록. (`app/services/providers/remote.py`, `tests/test_remote_provider.py`, 2026-12-26 `python -m pytest -q --tb=short`, 615e659)
- [x] 원격 실패 제안에 예약 비용과 청구 미확정 상태를 표시하고, 원장·run 합계와 일치하는지 검증. (`app/services/review.py`, `app/templates/proposal.html`, `tests/test_remote_provider.py`, `docs/reviews/remote-runner-followup.md`, 615e659)
- [x] 원격 LLM 소표본 평가 runner와 fixture와 분리된 원격 평가 run manifest(`provider_mode=remote`, 모델·토큰·비용·예산 기록) 구현·오프라인 검증. 실제 API 호출은 미수행. (`app/evaluate_remote.py`, `tests/test_remote_evaluation.py`, `docs/reviews/remote-runner-followup.md`, 615e659)
- [x] 소표본 원격 run의 사례 ID·가격 출처·사전 예산·원시 실패를 기록하고, 최소 분모 미달의 품질 합격 여부를 N/A로 검증. (`tests/test_remote_evaluation.py`, 117 tests passed, 615e659)

## Phase 4 — 평가

- [x] 잠긴 평가셋 실행 전 자료·gold·프롬프트·잠금 계획을 고정하고, 실행 시 코드·자료·프롬프트·모델 버전과 수용 기준을 run manifest에 기록. (`fixtures/eval_lock.json` 사전 잠금 + `app/evaluate.py` manifest의 `code_sha256`·`dataset_manifest_sha256`·`prompt_sha256`·`model_version`, `docs/reviews/phase-4.md`)
- [x] 질문별 정답, 근거 위치, HOLD recall/precision, 과잉 HOLD, 시간·비용·실패 이유 계산. (`app/evaluate.py`, `docs/reviews/phase-4.md` 지표표)
- [x] 원시 사례와 보고서를 재실행해 숫자 일치 확인. 실패를 포함해 README에 제한 명시. (`tests/test_evaluation.py::test_report_metrics_are_recomputed_from_raw_cases`, `test_two_runs_are_deterministic_except_timing`, README 한계 절)
- [x] 검색 후보·설정·재시도·실패를 포함한 run manifest에서 보고서 재집계. 분모 0과 소표본 지표의 공개 규칙 확인. (`tests/test_evaluation.py::test_empty_or_small_sample_fails_and_zero_denominator_is_na`, `manifest`의 search·retry_policy·failure_policy)
- [x] 현재 코드·의존성 선언·Python/OS 식별자와 원시 결과의 보관 위치를 기록. (`app/evaluate.py` manifest, `artifacts/evaluation_report_phase4-independent.json`, `artifacts/run_manifest_fixture-phase4-independent-20261226.json`, `docs/reviews/phase-4-independent-verification.md`; 설치된 패키지 전체 잠금은 아님)
- [x] 별도 검증 도구로 보고서·manifest 결속과 원시 사례의 분자·분모·값을 독립 대조하고 변조를 거부. 검증 기록에 산출물 경로와 SHA-256 보관. (`tools/verify_fixture_report.py`, `tests/test_fixture_report_verification.py`, `artifacts/verification_fixture-phase4-independent-20261226.json`, 2026-12-26)

## Phase 5 — 제출물

- [x] 실제 브라우저에서 발견한 `Origin: null` 동일 출처 폼 403을 계약·서버·회귀 테스트로 수정하고 교차 출처 차단을 재확인. (`app/main.py`, `tests/test_api.py`, Playwright 승인 흐름, `docs/reviews/phase-5-followup.md`)
- [x] 모바일 표의 열 너비·표 내부 스크롤을 실제 브라우저에서 확인하고 키보드·오류 화면 점검 결과를 기록. 스크린리더 수동 확인은 별도 상태로 남김. (`app/static/style.css`, `app/templates/question.html`, `scripts/check_browser.py`, `artifacts/browser-check/result.json`)
- [x] Docker 재현, 자동 테스트/CI, 실제 동작 화면·45~60초 영상 확인. (Docker 빌드·healthy·시드 16/32·컨테이너 fixture 평가/독립 검산, 로컬 121 tests, [성공한 Actions run](https://github.com/junwoo1206112/llm-evidence-answer-la/actions/runs/51965329977), [54.92초 영상](../../../docs/media/phase5-demo.webm); `docs/reviews/phase-5-followup.md`)
- [x] 공개 링크와 검증 범위를 README·포트폴리오 카드에 반영. 구현하지 않은 기능은 기재하지 않음. ([공개 코드 저장소](https://github.com/junwoo1206112/llm-evidence-answer-la), `docs/PORTFOLIO_CARD.md`, README. 공개 앱 배포·실제 원격 API 호출은 미수행으로 명시)

## Phase 6 — 틸다 지원용 선택 확장

- [ ] 별도 OpenSpec 변경 제안으로 모델/자료/`/predict` 계약·실험 기준 설정.
- [ ] Docker 모델 서빙 API 구현, 테스트와 p50/p95·오류율 측정.
- [ ] 결과를 문서 답변 평가와 분리해 공개. Kubernetes는 실제 실행 검증 후에만 언급.
