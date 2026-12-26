# 원격 호출 경계·소표본 runner 후속 증거

- 날짜: 2026-12-26
- 구현·검증 커밋: `615e659` (후속 체크박스·증거 연결은 별도 문서 커밋)
- 범위: 이전 작업 트리의 원격 호출 경계 변경과 `app/evaluate_remote.py` 소표본 runner. 실제 외부 API 호출은 아직 수행하지 않았다.
- 검토 방식: 제품(A)은 원격/fixture 화면 분리와 비용 문구, 서버(B)는 입력·동시성·사전 예산·잠긴 자료 대조, 평가(C)는 최소 분모 N/A와 별도 원시 run을 확인했다. 독립 외부 전문가 검증이 아니다.

## 실행 증거

- `python -m pytest -q --tb=short`: 117개 수집, 전체 통과. Starlette/httpx deprecation 경고 1건.
- `python tools/generate_dataset.py --check`: 합성 문서 16건, 질문 32건 일치.
- `python -m app.evaluate --report artifacts/evaluation_report_runner-check.json --run-id fixture-runner-check`: fixture 16건 `passed=True`, `status_match=1.0`, `reason_match=1.0`, `hold_recall=9/9`. 원격 LLM 품질 수치가 아니다.
- `tests/test_remote_evaluation.py`: 주입 transport의 원격 성공·500 HOLD, 비용 원장, run 분리, eval 질문 제한, 사전 요청 수 한도, 변경된 DB 질문 차단, 화면 분리 확인.
- `ruff format --check .`, `ruff check .`, `git diff --check`: 모두 통과.
- 키·검토 토큰이 없는 현재 셸에서 `python -m app.evaluate_remote --run-id remote-preflight-no-key --case-id Q-17 --price-source-url https://example.com/price`: `REVIEW_TOKEN` 미설정으로 외부 호출 전에 종료(예상된 exit 1).

## 남은 조건

- 현재 셸에는 `REMOTE_LLM_API_KEY`와 `REVIEW_TOKEN`이 없다. 실제 API 호출, 실제 제공자 가격 검증, 모델 품질 측정은 미실행이다.
- 후속으로 `--env-file` 로컬 설정 경로를 추가했다. Git 제외 `.env`의 허용된 KEY=VALUE만 데이터로 읽고 셸 코드를 실행하지 않는지 합성 키 테스트로 확인한다.
- 후속 검증: `python -m pytest -q --tb=short` 118개 수집·전체 통과, `ruff format --check .`, `ruff check .`, `git diff --check` 통과. 현재 `.env` 파일도 없으며 실제 호출은 여전히 미실행이다.
- 실행 전 모델 확인: OpenAI의 `gpt-4.1-mini` 모델 문서는 현재 deprecated로 표시한다(https://developers.openai.com/api/docs/models/gpt-4.1-mini). 기본 허용 목록의 모델 ID가 실제 계정·API와 호환되는지, 가격과 요청 필드가 맞는지 재확인해야 한다. 이 기록은 실제 호출 증거가 아니다.
- `openspec` CLI가 현재 셸 PATH에 없어 변경 후 strict 검증은 미실행이다.
- 원격 소표본은 잠긴 전체 평가의 최소 분모를 충족하지 않으며 품질 관문은 N/A다. fixture와 지표를 합치지 않는다.
