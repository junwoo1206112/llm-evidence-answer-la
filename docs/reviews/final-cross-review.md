# 최종 A/B/C 교차 검증 — Evidence Answer Lab

- 날짜: 2026-12-26
- 범위: Phase 0~4 구현과 Phase 5 문서·파일, `docs/HANDOFF.md`, `README.md`, OpenSpec 작업 목록
- 방식: 독립 서브에이전트 3개 세션(A 제품·검토, B 보안·신뢰성·정직성, C QA·평가·프로세스)이 저장소를 읽기 전용으로 검토.
  각 세션은 파일을 수정하지 않았다.
- 초기 판정: **A CONDITIONAL, B CONDITIONAL, C CONDITIONAL**. 아래 지적을 반영한 뒤 로컬 테스트·평가를 재실행했다.

## 반영한 주요 지적

| ID | 지적 | 조치 | 확인 |
|---|---|---|---|
| F-1 | `docs/HANDOFF.md`가 "Phase 5 Docker 재현까지 완료"라고 과장하고 Phase 5 문서·README와 모순 | HANDOFF를 "Docker 파일만 작성, 빌드·실행·원격 CI·영상·공개 링크 미검증"으로 정정 | `docs/HANDOFF.md`, `docs/reviews/phase-5.md` 일치 |
| F-2 | HOLD 화면이 같은 fixture 제안만 반복하게 만드는 막다른 길 | HOLD 문구를 "fixture는 같은 질문에 같은 제안, 근거 없는 질문은 HOLD가 정상"으로 명확화. 원격 provider가 설정된 경우 질문 화면에서 `remote` 새 제안 선택 가능 | `tests/test_ui.py`, `app/templates/question.html` |
| F-3 | 평가 안전 관문 중 `stale_digest_approved`·`key_exposure`가 하드코딩 0으로 측정된 척 함 | run이 측정하는 것은 `unauthorized_approved`뿐임을 `checks.safety_gates_measured`/`safety_gates_not_evaluated_in_this_run`/한계에 공개. 나머지는 계약 테스트 담당으로 명시 | `tests/test_evaluation.py`, `docs/reviews/phase-4.md` |
| F-4 | 평가 중 제공자 실패가 `MISSING_SUBQUESTION`으로 둔갑 | 제공자 예외를 `PROVIDER_*` 코드 HOLD로 기록하고 실패 수·과잉 HOLD 분모에 포함. 실패 주입 테스트 추가 | `tests/test_evaluation.py::test_provider_failure_is_recorded_as_explicit_hold_reason_and_fails_gate` |
| F-5 | EA-04 원격 평가 run 분리를 완료한 것처럼 서술 | 원격 제안 저장만 `provider_mode`로 분리되고 **원격 평가 runner·run은 미구현**임을 tasks·README·phase-3·phase-4에 명시. tasks에 `Phase 3-후속` 미완료 항목 추가 | `openspec/.../tasks.md`, `README.md` |
| F-6 | 원격 비용 정산이 한도를 초과해도 커밋됨. 예약 추정이 입력 토큰을 무시 | 예약 비용을 입력+출력 각각 max_tokens로 보수적 계산. 정산 시 한도 초과면 커밋하지 않고 예약 비용을 불확실 비용으로 보존 후 `BudgetExceeded` → `PROVIDER_BUDGET_EXCEEDED` HOLD | `tests/test_remote_provider.py::test_budget_ledger_rejects_commit_over_budget_and_keeps_uncertain` |
| F-7 | 원격 응답 `usage`가 비정상이면 500 | 토큰 사용량 파싱 실패를 `PROVIDER_BAD_OUTPUT` HOLD + 불확실 비용 보존으로 매핑. 408·OSError 경로 테스트 추가 | `tests/test_remote_provider.py` |
| F-8 | 원격 요청에 후보 문서 발췌만 넣어 원격 모델이 정확한 문자 위치를 인용할 수 없음 | 요청 payload에 후보 문서의 전체 본문(`text`)을 포함하고 테스트로 확인 | `tests/test_remote_provider.py::test_remote_success_...` |
| F-9 | 잠금 파일 자체(문턱값·최소 사례) 변조를 평가가 잡지 못함 | 코드에 잠긴 문턱값·최소 사례·안전 관문 앵커를 두고 `eval_lock.json`과 다르면 `EvaluationLockError`. `policy_version`·`prompt_version` 일치 검증. 문턱값 완화 테스트 추가 | `tests/test_evaluation.py::test_weakened_lock_thresholds_are_refused` |
| F-10 | 분모 0에서 위반/실패 건수 지표가 0.0으로 통과처럼 보임 | `unauthorized_approved`·`provider_failure_count`는 분모 0일 때 `value=null`(N/A), 문턱값 통과로 보지 않음 | `tests/test_evaluation.py::test_empty_or_small_sample_fails_and_zero_denominator_is_na` |
| F-11 | 문장별 사유(`sentence_index`)가 UI에서 사라지고, stale 제안이 "게이트 통과"로 표시됨. 출처 문서 누락 시 버전을 문서 ID 자리에 표시 | 문장 카드에 사유 표시, stale이면 "저장된 결과는 통과였으나 현재 digest와 달라 승인 불가" 표시, 문서 ID를 별도 전달 | `tests/test_ui.py` |
| F-12 | `REVIEW_TOKEN` 미설정에도 판정 폼 표시 | 토큰 미설정 시 폼 숨김과 경고 표시 | `tests/test_ui.py`, `app/api/pages.py` |
| F-13 | README "오류는 항상 JSON"이 UI 폼 오류와 불일치 | "JSON API 오류는 ...; UI 폼 오류는 HTML 재렌더"로 정정 | `README.md` |
| F-14 | artifacts의 보고서/run manifest가 서로 다른 run·이전 코드 해시 | 코드 동결 후 기준선 run을 다시 실행해 같은 `run_id`의 보고서·manifest 쌍을 갱신하고 README·phase 문서에 반영 | `artifacts/evaluation_report.json`, `artifacts/run_manifest_fixture-baseline-20261226.json`, `docs/reviews/phase-4.md` |

## 반영하지 않거나 남긴 것

- **원격 평가 runner 구현(C 제안):** 실제 키·비용 승인 없는 상태에서 원격 평가 실행 경로를 새로 만드는 것은 이번 범위를 넘고,
  검증되지 않은 원격 수치를 만들 위험이 있어 구현하지 않았다. tasks에 미완료 항목으로 명시했다.
- **실제 외부 LLM API 호출·Docker 빌드·원격 CI·영상·공개 링크:** 각각 키/비용 승인, Docker daemon, 원격 push 권한, 촬영·배포가
  없어 수행하지 않았다. 체크박스는 미완료로 유지한다.
- **수동 브라우저 키보드·모바일·스크린리더 확인:** 자동 HTML 테스트만 수행했고 수동 확인은 하지 않았다.
- **예상 승인 성공률·근거 적합성 수기 판정:** 이번 fixture 평가에서 측정하지 않음을 `docs/EVALUATION_PLAN.md`와 한계에 명시했다.
- **레거시 절대 경로·PII 검사 보강:** `--check`의 PII 검사는 테스트에서 수행하고, `--check` 자체에는 추가하지 않았다.

## 2차 보안·정확성 재검토 반영 (B expert FAIL → 보완)

초기 반영 후 B 전문가가 다시 읽기 전용으로 검토해 다음 결함을 찾았다. 모두 수정하고 회귀 테스트를 보강했다.

| ID | 문제 | 조치 |
|---|---|---|
| B-H1 | 문서·질문 변경 후 현재 재계산 digest를 보내면 stale 제안도 승인 가능 | 저장된 `digest`와 현재 계산 digest가 다르면 요청 digest와 무관하게 409 거부. 신규 digest 제출 시도·질문 수정 후 재시도 테스트 추가 |
| B-H2 | 원격 응답에 `usage`가 없으면 토큰 0·비용 0으로 커밋 | `usage.prompt_tokens`·`completion_tokens`가 음수 아닌 정수로 반드시 있어야 하며 없거나 비정상이면 불확실 비용으로 정산하고 `PROVIDER_BAD_OUTPUT` HOLD |
| B-H3 | 예약 비용이 입력 토큰을 무시하고, 초과 정산을 예약 비용으로 과소 기록 | 요청 프롬프트 UTF-8 바이트를 입력 토큰 상한으로 포함해 예약. 초과 정산은 실제 비용을 불확실 비용으로 기록하고 `PROVIDER_BUDGET_EXCEEDED` HOLD |
| B-H4 | 비정상 하위 항목 타입이 500, 프롬프트 파일 문제·게이트 예외가 예약 누수/500 | 게이트가 문자열이 아닌 하위 항목 ID를 사유 코드로 거부. 원격 요청 준비(프롬프트 읽기 포함)를 예약 전에 수행하고 실패 시 예약 없이 `PROVIDER_BAD_OUTPUT` HOLD. 제공자 처리의 예상치 못한 예외도 `ProviderError`로 HOLD |
| B-H5 | digest가 인용 문서만 묶어 새 정책 버전 추가를 감지 못함 | input digest에 전체 문서 정책 문맥(모든 문서 버전·정책 키·해시·본문)을 포함해 문서 추가·변경 시 기존 제안이 stale이 됨 |
| B-H6 | 원격 제안 생성이 인증 없이 비용을 쓰고 Compose가 알려진 토큰·전체 인터페이스로 열림 | 원격 제안 생성에 `X-Review-Token`/UI 토큰 필수. `Origin`/`Sec-Fetch-Site` 교차 출처 상태 변경 403 미들웨어. Compose는 `127.0.0.1:8000` 바인딩과 필수 `REVIEW_TOKEN` 환경 변수 요구 |
| B-M1 | 비ASCII 토큰 비교 시 500 | UTF-8 바이트로 `hmac.compare_digest` 비교. UI 폼 한글 토큰 403 테스트 |
| B-M2 | 공백·충돌 하위 질문 ID와 UI 리뷰 길이 검증 우회 | 공백 ID 422, 질문 간 ID 충돌 409, UI 리뷰는 `ReviewCreate` Pydantic 검증 재사용 |
| B-M3 | 500 응답 보안 헤더 누락, UI bool span 오판 | 500 응답에 보안 헤더 부착. UI span 검증에서 bool 거부 |
| B-M4 | `INSERT OR REPLACE`가 append-only 트리거를 우회 | SQLite 연결에 `PRAGMA recursive_triggers = ON` 적용, REPLACE 시도 차단 테스트 추가 |

## 최종 검증 (로컬, 2026-12-26, Windows 11, Python 3.12.10)

| 검증 | 결과 |
|---|---|
| `python -m pytest -q` | **108 passed** |
| `python -m ruff format --check .` / `ruff check .` | 통과 |
| `python tools/generate_dataset.py --check` | `dataset_version=evidence-answer-lab-2026-12-26.1`, 16문서·32질문(dev 16/eval 16) 일치 |
| `python -m app.evaluate --report artifacts/evaluation_report.json --run-id fixture-baseline-20261226` | `passed=True`, `status_match=1.0`, `reason_match=1.0`, `hold_recall=1.0 (9/9)`, `false_hold_rate=0.0 (0/7)`, `citation_span_validity=1.0` (fixture 계약 검증) |
| `openspec validate --all --strict` | `change/build-evidence-answer-lab` 1 passed, 0 failed (미완료 태스크가 있어 아카이브 안 함) |
| Docker | `docker compose build` 실패(Docker daemon 미실행) — 이미지 빌드·컨테이너 실행 미검증 |
| 원격 CI·배포·영상 | 미실행·미제작 |

## 남은 위험

- fixture 평가는 LLM 품질이 아니며 소표본·자체 gold·정책군 분리 한계를 가진다.
- 원격 모드는 오프라인 주입 transport로만 검증했고 실제 제공자·가격·모델·네트워크 동작은 미검증이다.
- Docker daemon·원격 CI·영상·공개 링크·수동 접근성 확인이 끝나기 전에는 Phase 5 완료나 공개 가능 상태라고 주장하지 않는다.
