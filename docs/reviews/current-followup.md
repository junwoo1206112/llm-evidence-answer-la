# 현재 작업 트리 후속 검토

현재 작업 트리는 이전 fixture 기준선 이후의 미커밋 변경을 포함한다. 아래 A/B/C는 작업자의 관점별 검토이며 독립 외부 전문가 인증이 아니다.

| 관점 | 확인한 문제 | 처리 |
|---|---|---|
| A 제품 | 판정 오류 뒤 별칭·사유·판정이 사라짐 | 폼 값을 복원하고 비밀 토큰은 복원하지 않음. 자동 테스트 추가. 실제 브라우저 키보드·모바일 확인은 미완료 |
| B 서버·보안 | 원격 실패 비용 0 표시, 입력 크기·동시 전송 한도 부재 | OpenSpec EA-04와 후속 작업에 명시. 실제 원격 호출 전 구현 필요 |
| C 평가 | 기준선 코드와 현재 코드가 다름, 동일 함수 재집계를 독립 검증으로 읽을 위험 | 현재 작업 트리 fixture 평가를 별도 run으로 실행. 독립 집계·환경 식별자 보강은 미완료 |

## 실행 증거

- `python tools/generate_dataset.py --check`: 합성 자료 일치.
- `python -m pytest -q --tb=short`: 109 passed. Starlette/httpx deprecation 경고 1건.
- `python -m app.evaluate --report artifacts/evaluation_report_current.json --run-id fixture-current-review`: fixture 16건 `passed=True`; `status_match=1.0`, `reason_match=1.0`, `hold_recall=9/9`, `false_hold_rate=0/7`.
- `ruff format --check .`, `ruff check .`, `git diff --check`: 통과(폼 수정 전 실행; 최종 재검 필요).
- `docker info --format '{{.ServerVersion}}'`: Docker daemon 연결 실패. 컨테이너 재현을 완료로 표시하지 않는다.

실제 외부 LLM 호출과 원격 평가 runner, 원격 CI, 수동 접근성 점검, 영상·공개 링크는 아직 완료되지 않았다. fixture 수치는 LLM 품질 지표가 아니다.

## 원격 호출 경계 후속 작업

- B 관점의 비용 표시 결함을 수정해 예약 후 실패 제안에 `cost_accounting.status=uncertain`, 예산 반영액, run ID를 남긴다. 청구 확정액으로 표현하지 않는다.
- 입력 메시지 UTF-8 바이트 상한과 run 원장의 동시 예약 상한을 추가했다. 전송 전 초과는 각각 `PROVIDER_INPUT_LIMIT`, `PROVIDER_CONCURRENCY_LIMIT` HOLD다.
- A 관점: 제안 화면은 청구 미확정 금액과 전송 전 중단을 분리해 보여준다. C 관점: 새 오프라인 테스트와 fixture 평가는 별도 증거이며 실제 LLM 품질 지표로 합치지 않는다.
- 검증: `python -m pytest -q --tb=short`(112건 수집, 전체 통과), `python tools/generate_dataset.py --check`, `python -m app.evaluate --report artifacts/evaluation_report_remote-boundary.json --run-id fixture-remote-boundary-check`(`passed=True`, fixture 16건), `ruff format --check .`, `ruff check .`, `git diff --check` 통과.
- 실제 원격 API 호출은 하지 않았다. OpenSpec CLI는 현재 셸에서 확인되지 않아 변경 후 strict 검증은 미실행이다.
