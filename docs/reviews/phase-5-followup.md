# Phase 5 후속 — Docker·브라우저·영상 증거

- 날짜: 2026-12-26
- 상태: **Phase 5 코드 제출 증거 완료.** Docker·로컬 브라우저·공개 영상·공개 코드 저장소·원격 CI 성공을 확인했다. 공개 앱 배포·스크린리더 수동 확인·실제 원격 LLM API 호출은 미수행이다.
- 자료: 전부 합성. 아래 fixture 수치는 게이트 계약 검증이며 원격 LLM 성능이 아니다.

## A/B/C 교차 검토와 수정

| 관점 | 발견 | 수정·확인 |
|---|---|
| A. 제품·검토 | 모바일 후보 문서 표가 한 글자씩 줄바꿈되어 읽기 어려웠다. | 열 최소 너비와 표 내부 가로 스크롤, 좁은 화면 안내를 추가했다. 390px Chromium 스크린샷과 페이지 전체 가로 넘침 없음·표 내부 스크롤 확인. |
| B. 보안·서버 | 실제 Chromium 폼 POST는 `Referrer-Policy: no-referrer`에서 `Origin: null`, `Sec-Fetch-Site: same-origin`을 보냈고 서버가 403으로 잘못 차단했다. | 이 조합만 허용하고 `cross-site`·`same-site`·Fetch Metadata 부재의 null Origin과 타 출처 Origin은 계속 403으로 거부한다. API 테스트와 실제 브라우저 승인 흐름 확인. |
| C. QA·증거 | Docker·CI·영상 파일의 존재와 실제 실행을 혼동할 위험이 있었다. | 빌드·healthy·시드·컨테이너 내부 평가/검산·영상 길이/해시, 성공한 Actions run·artifact를 개별 기록했다. 공개 앱 배포는 미완료로 남겼다. 이 A/B/C는 작업자의 관점별 교차 점검이며 독립 외부 전문가 검토가 아니다. |

## 실행 증거

| 명령·확인 | 결과 |
|---|---|
| `docker compose config --quiet`, `docker compose build --quiet`, `docker compose up -d` (`REVIEW_TOKEN` 로컬 데모값) | 성공. 이미지 ID `sha256:01b557956d914edbb813d9ef3632fe47ce7fdd1be12402613b248b5fdb7d77c1` |
| `docker compose ps`, `GET http://127.0.0.1:8000/health` | `healthy`, HTTP 200, `database=ok`, `version=0.1.0`; 127.0.0.1:8000에만 바인딩 |
| 컨테이너 DB 조회·시드 로그 | 합성 문서 16건·질문 32건. 재시작 뒤 시드는 중복 삽입 0건 |
| `docker compose exec -T gateway python -m app.evaluate --report /app/artifacts/evaluation_report_docker_verified.json --run-id fixture-docker-verified-20261226` | fixture 16건 `passed=True`, `hold_recall=9/9`, `false_hold_rate=0/7` |
| `docker compose exec -T gateway python tools/verify_fixture_report.py --report /app/artifacts/evaluation_report_docker_verified.json --manifest /app/artifacts/run_manifest_fixture-docker-verified-20261226.json` | `verified=True`, 16건 |
| `python scripts/check_browser.py` | Playwright Chromium 키보드·오류·HOLD·390px 모바일 점검 11/11 통과. `artifacts/browser-check/result.json`, `desktop-error.png`, `mobile-question.png` |
| `python scripts/record_demo.py` (`REVIEW_TOKEN` 로컬 설정) | 실제 브라우저의 질문 → 후보 → 제안·근거 → 사람 승인 → HOLD → 평가 화면. [공개 영상](../media/phase5-demo.webm)은 브라우저 메타데이터 기준 54.92초, 5,929,008 bytes, SHA-256 `680e5c25daf58b77450d14132704a667c2f585ca18c0eb5cbeb17400725bd0a9` |
| `python -m pytest -q --tb=short`, `python tools/generate_dataset.py --check`, `python -m ruff format --check .`, `python -m ruff check .`, `git diff --check` | 121 tests 통과, 합성 자료 일치, format/lint/diff 통과. Starlette/httpx deprecation 경고 1건 |
| `python -m app.evaluate --report artifacts/evaluation_report_phase5-local.json --run-id fixture-phase5-local-20261226` + 별도 검산 CLI | 로컬 fixture 16건 `passed=True`, `verified=True` |
| [Actions run 51965329977](https://github.com/junwoo1206112/llm-evidence-answer-la/actions/runs/51965329977) (`ab437e0`) | `success`: checkout/install, format, lint, dataset integrity, 121 tests, fixture 평가, 별도 검산, `evaluation-artifacts` 업로드(artifact ID `17918627195`) 모두 성공 |

## 재현·남은 조건

### 첫 원격 CI 실패와 수정

- 첫 push의 [Actions run 51965025465](https://github.com/junwoo1206112/llm-evidence-answer-la/actions/runs/51965025465)은 `Dataset integrity` 단계에서 실패했다. 로그는 `eval_lock.json의 manifest_sha256이 manifest와 다릅니다.`를 기록했다. 테스트·평가는 그 뒤 단계라 실행되지 않았다.
- 원인: 잠긴 fixture는 Windows 작업 트리의 CRLF 바이트로 해시를 기록했지만 기존 `.gitattributes`의 `eol=lf`가 Git blob을 LF로 바꿨다. Linux CI의 checkout은 LF blob을 받아 해시가 달랐다.
- 수정: `.gitattributes`에서 `fixtures/*.json`과 `fixtures/prompt_template.txt`의 텍스트 정규화를 끄고 `git add --renormalize fixtures`로 잠긴 파일의 **원래 바이트**를 Git blob에 보존했다. 잠긴 gold·문턱값·수용 기준의 내용은 바꾸지 않았다. 새 [Actions run 51965329977](https://github.com/junwoo1206112/llm-evidence-answer-la/actions/runs/51965329977)은 모든 단계가 성공했다.

- 데모·브라우저 스크립트는 로컬에서 Playwright Python과 Chromium이 설치되어 있어야 한다. `REVIEW_TOKEN`은 `record_demo.py` 실행 때만 환경 변수로 전달한다. 스크린샷·평가 산출물과 영상 원본은 `artifacts/` 아래 Git 제외 파일이며, 검토한 영상 사본만 `docs/media/phase5-demo.webm`으로 공개했다. 실제 키·고객 자료는 사용하지 않았다.
- 초기 로컬 검증 시점에는 Git remote가 없었다. 이후 [공개 GitHub 저장소](https://github.com/junwoo1206112/llm-evidence-answer-la)를 생성하고 `origin`을 연결해 원격 CI 성공 run을 확인했다.
- 실제 스크린리더 사용 점검과 모바일 실기기 점검은 미수행이다. Playwright 검사 통과를 수동 접근성 완료로 바꾸지 않는다.
- 공개 앱 배포·URL은 아직 없고 포트폴리오 카드는 `docs/PORTFOLIO_CARD.md`다. 공개 저장소는 코드·영상 제출물이며 실행 중인 공개 앱을 뜻하지 않는다.
