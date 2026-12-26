# Phase 4 후속 — fixture 보고서 독립 검산

- 날짜: 2026-12-26
- 범위: 실제 API 호출 없이 현재 코드의 fixture 평가 run을 새로 생성하고 원시 사례에서 별도 구현으로 검산.
- 기록 위치: 로컬 Git 제외 `artifacts/evaluation_report_phase4-independent.json`, `artifacts/run_manifest_fixture-phase4-independent-20261226.json`, `artifacts/verification_fixture-phase4-independent-20261226.json`.

## A/B/C 교차 검토

| 관점 | 확인·개선 |
|---|---|
| A. 제품 | fixture 수치를 원격 LLM 품질로 읽을 위험이 있어 검증 기록과 README에 `provider_mode=fixture`, 원시 사례 일치 검산의 범위를 명시했다. |
| B. 서버·보안 | 서로 다른 run의 파일을 짝지을 위험을 막기 위해 run ID·모드·현재 코드/자료/의존성 선언 SHA-256과 Python/OS 식별자를 검사한다. 검증 파일에는 API 키·토큰을 담지 않는다. |
| C. 평가 | 기존 `compute_metrics` 재호출은 독립 검산이 아니어서 `tools/verify_fixture_report.py`에서 분자·분모·값을 별도로 계산한다. 잠긴 gold의 기대값·인용, eval 질문 누락, 인용 범위, 상태/사유/항목 플래그의 자기 모순, 문턱값·최소 사례·최종 판정 불일치를 거부한다. 변경된 지표·gold 기대값·혼합 run을 테스트했다. |

## 실행 증거

| 명령 | 결과 |
|---|---|
| `python -m pytest -q --tb=short` | 121 passed, Starlette/httpx 경고 1건 |
| `python tools/generate_dataset.py --check` | 합성 문서 16건·질문 32건, dev/eval 각 16건 일치 |
| `python -m ruff format --check .`, `python -m ruff check .`, `git diff --check` | 통과 |
| `python -m app.evaluate --report artifacts/evaluation_report_phase4-independent.json --run-id fixture-phase4-independent-20261226` | fixture 16건, `passed=True`, `hold_recall=9/9`, `false_hold_rate=0/7` |
| `python tools/verify_fixture_report.py --report artifacts/evaluation_report_phase4-independent.json --manifest artifacts/run_manifest_fixture-phase4-independent-20261226.json` | `verified=True`, 16건, 별도 검증 JSON 생성 |

검증 기록의 보고서 SHA-256은 `64583a426c01efdfcab102a867aaeb3cf89f307b381c59656af4ef921f3824f2`, manifest SHA-256은 `177c2028b8c220591e53081f92bfbf535d23464ca79f98db657e07005920366e`다. 현재 코드·의존성 선언(`pyproject.toml`)·Python/OS 식별자만 기록한다. 보고서의 인용에는 발췌 본문이 없어 `valid=true`의 버전·범위는 검산하지만 원문 발췌 일치는 다시 판정할 수 없다. 실제 설치 패키지 전체 버전 잠금, 독립 사람 검토, 원시 사례의 사실성·인용 문맥 적합성, 실제 LLM 품질은 검증 범위가 아니다. 산출물은 Git에서 제외된 로컬 파일이므로 다른 환경에서는 명령으로 새 run을 만들어야 한다.

Phase 5의 Docker 빌드·컨테이너 실행과 원격 CI는 여전히 미검증이다. 현재 Docker 데몬 연결은 실패했다.
