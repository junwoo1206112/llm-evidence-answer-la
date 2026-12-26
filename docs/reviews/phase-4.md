# Phase 4 — 잠긴 평가와 원시 결과 재집계

후속 상태: 원격 소표본 runner는 이후 구현되어 주입 transport로 검증했다(실제 API 호출 없음).
현재 코드의 별도 fixture run 독립 검산과 환경·산출물 기록은 `docs/reviews/phase-4-independent-verification.md`를 참조한다.
아래 본문은 최초 Phase 4 완료 당시의 기록이다.

- 날짜: 2026-12-26
- 상태: **완료(로컬 fixture 계약 검증). 원격 LLM 평가 run은 미수행.**
- 범위: 잠긴 eval 16건 fixture 평가, run manifest(코드·자료·잠금·프롬프트·모델 버전), 사례별 원시 결과,
  지표 계산·재집계 검증, 결정론 비교, lock 변조 거부, CLI·API·평가 화면
- 증거: `app/evaluate.py`, `tests/test_evaluation.py` (8 tests), `artifacts/evaluation_report.json`,
  `artifacts/run_manifest_fixture-baseline-20261226.json` (artifacts는 git 미추적)

## A/B/C 교차 검토 반영

| 관점 | 지적 | 반영 |
|---|---|---|
| A. 제품 | fixture 수치를 LLM 품질처럼 보여 주면 안 됨 | 보고서에 `fixture_contract_check_only: true`, provider_mode=fixture, 한계에 "LLM 품질 지표 아님·원격 미수행" 명시. README·평가 화면에도 같은 고지 |
| B. 보안·정직성 | 잠긴 자료·문턱값을 바꾸면 평가가 조용히 통과할 수 있음 | `eval_lock.json`의 manifest·gold·prompt 해시를 실행 전에 검증하고, 하나라도 다르면 `EvaluationLockError`로 실행 거부. 테스트로 변조 거부 확인 |
| C. QA·평가 | 지표를 보고서에서만 계산하면 재집계 일치를 증명할 수 없음 | `raw_cases` 16건에서 `compute_metrics`로 다시 계산해 보고서 지표와 일치 확인(`recompute_verified`). 두 번 실행의 지표·체크·사례 요약·원시 결과(timing 제외) 동일성 확인. 분모 0은 `value: null`(N/A), 최소 사례 미달·문턱값 실패·회귀는 `passed=false` |

## 잠금·manifest

- 실행 전 `fixtures/eval_lock.json`(Phase 0) 사용: 지표 단위·분모, 실패 처리, 최소 사례, 문턱값, 안전 관문.
- run manifest 기록 항목: `dataset_version`, `policy_version`, `prompt_version`, `dataset_manifest_sha256`,
  `eval_lock_sha256`, `gold_sha256`, `prompt_sha256`, `code_sha256`(app/*.py), `provider_mode=fixture`,
  `model_id=fixture-provider`, `model_version=fixture-1.0.0`, 예산 0, 검색·재시도·실패 정책, 문턱값·안전 관문.
- 원시 사례 항목: 기대/실제 상태·사유 코드, 게이트 사유, 항목별 기대/실제 판정, 인용 유효성, gold 인용 일치,
  검색 후보 수, 재시도 0, provider·토큰·비용·지연.

## 실행 결과 (fixture 계약 검증, 2026-12-26)

| 지표 | 값 | 분모 |
|---|---|---|
| status_match | 16/16 (1.0) | eval 16건 |
| reason_match | 16/16 (1.0) | eval 16건 |
| item_verdict_match | 23/24 (0.958) | 기대 항목 24개(의도적 하위 질문 누락 1건) |
| hold_recall | 9/9 (1.0) | 기대 HOLD 9건 |
| hold_precision | 9/9 (1.0) | 실제 HOLD 9건 |
| false_hold_rate | 0/7 (0.0) | 기대 검토 대기 7건 |
| citation_span_validity | 11/11 (1.0) | 양성 사례 인용 11개 |
| gold_citation_match | 11/11 (1.0) | 양성 사례 기대 인용 11개 |
| unauthorized_approved | 0 (위반 수) | eval 16건 |
| provider_failure_count | 0 (실패 수) | eval 16건 |
| passed | true | 문턱값·최소 사례 충족, 측정된 안전 관문(`unauthorized_approved`) 0 |
| 비용·토큰 | 0 USD, 입력/출력 0 tokens | fixture는 외부 호출 없음 |

## 실행 증거

| 검증 | 결과 |
|---|---|
| `python -m app.evaluate --report artifacts/evaluation_report.json --run-id fixture-baseline-20261226` | `status_match=1.0`, `reason_match=1.0`, `hold_recall=1.0 (9/9)`, `false_hold_rate=0.0 (0/7)`, `citation_span_validity=1.0`, `passed=True` |
| `python -m pytest -q` | 102 passed at Phase 4 completion; after final A/B/C fixes 108 passed (`test_evaluation.py` 10개 포함) — `docs/reviews/final-cross-review.md` |
| lock 변조 | `provider_proposals.json` 수정 후 `EvaluationLockError`로 실행 거부 |
| 재집계·결정론 | raw_cases 재집계 = 보고서 지표, 두 run의 지표·원시 결과(timing 제외) 동일 |
| 분모 0/소표본 | 빈 사례는 `value: null`, 5건 소표본은 `minimum_cases_met=false`, `passed=false` |
| API·화면 | `GET /evaluation/runs/fixture-baseline-20261226` 200, `/evaluation`에 지표·한계·PASS 표시 |

## 안전 관문 공개 범위 (구현 후 A/B/C 재검토 반영)

- 이 fixture 평가 run이 실제로 측정하는 안전 관문은 `unauthorized_approved` 하나다. 평가 run은 승인 API를 호출하지 않으므로
  이 값 0은 "승인 우회 차단이 측정됐다"가 아니라 "평가 run에서 승인 상태가 만들어지지 않았다"는 뜻이다.
  승인 우회·strict 권한·digest 불일치 차단은 `tests/test_api.py`·`tests/test_review_atomicity.py`가 담당한다.
- `stale_digest_approved`와 `key_exposure`는 이 run에서 평가하지 않는다. 보고서의 `checks.safety_gates_not_evaluated_in_this_run`에
  명시하고 passed 계산에도 쓰지 않는다. 각각 `tests/test_api.py::test_digest_mismatch...`, `tests/test_remote_provider.py::test_remote_success...`가 검증한다.
- 잠금 앵커: `app/evaluate.py`의 `LOCKED_MINIMUM_CASES`·`LOCKED_THRESHOLDS`·`LOCKED_SAFETY_GATES`와 `fixtures/eval_lock.json`이
  다르면 `EvaluationLockError`로 거부한다. `policy_version`·`prompt_version`도 manifest와 일치해야 한다.
- 제공자 실패 주입: 평가 중 제공자 예외가 나면 `MISSING_SUBQUESTION` 같은 게이트 사유가 아니라 `PROVIDER_*` 코드로 HOLD를 기록하고
  실패 수·과잉 HOLD 분모에 포함해 `passed=false`로 만든다.
- 분모 0이면 위반/실패 건수 지표(`unauthorized_approved`, `provider_failure_count`)도 `value=null`(N/A)이며 문턱값을 통과로 보지 않는다.

## 남은 위험

- 이 결과는 fixture 게이트 계약 검증이며 실제 LLM 성능이 아니다. 원격 LLM 평가 runner는 아직 구현하지 않았으므로
  원격 평가 run은 실제 API 호출·비용 승인과 별도 runner 구현 후 별도 run_id·manifest로 수행해야 하며 이 보고서와 합치면 안 된다.
- p50/p95는 환경 의존이라 성능 수치로 README에 옮기지 않는다.
