# Phase 5 — 제출물·재현 (부분 완료)

후속 상태: Docker daemon을 시작해 이미지 빌드·healthy·컨테이너 평가/검산을 확인하고 실제 브라우저 54.92초 영상을 만들었다.
원격 CI·공개 링크는 여전히 미완료다. 최신 증거는 `docs/reviews/phase-5-followup.md`를 참조한다.
아래는 최초 Phase 5 시점의 기록이다.

- 날짜: 2026-12-26
- 상태: **부분 완료.** Dockerfile·Compose·.dockerignore·CI 워크플로·README·HANDOFF를 작성했으나
  **Docker 이미지 빌드·실행, 원격 CI, 45~60초 영상, 공개 링크는 실제로 확인하지 않았다.**
- 이유: 이 작업 환경에 Docker Desktop/daemon이 실행 중이지 않아(`docker compose build`가
  `npipe:////./pipe/dockerDesktopLinuxEngine` 연결 실패) 컨테이너 빌드·실행을 검증할 수 없었다.
  원격 Git 저장소·GitHub Actions 실행 권한도 사용하지 않았고, 데모 영상·공개 배포도 하지 않았다.

## 만든 파일

| 파일 | 내용 |
|---|---|
| `Dockerfile` | `python:3.12-slim`, 비루트 `appuser`(uid 10001), `/health` HEALTHCHECK, 시작 시 `scripts/seed_demo.py` 후 uvicorn |
| `docker-compose.yml` | 8000 포트, `evidence-data` 볼륨, 환경 변수(로컬 데모 토큰 기본값은 로컬 데모 전용), HEALTHCHECK |
| `.dockerignore` | `.git`, `.venv`, `data`, `artifacts`, `tests`, `docs`, `.env`, `.openspec-tmp` 등 제외 |
| `.github/workflows/ci.yml` | Python 3.12 설치, ruff format/check, 데이터셋 검사, pytest, 잠긴 fixture 평가, report·manifest artifact 업로드. 비밀키·외부 API 없음 |
| `README.md` | 실제 검증된 fixture 기준선·한계·실행법·API·원격 계약 요약, 미검증 사항 명시 |
| `docs/HANDOFF.md` | 인수인계: 현재 상태, 불변 계약, 검증 명령, 미완료 작업 |

## A/B/C 교차 검토 반영

| 관점 | 지적 | 반영 |
|---|---|---|
| A. 제품 | 구현하지 않은 기능·수치를 README에 쓰면 안 됨 | README 상태에 Phase 0~4 로컬 검증, Phase 3 실제 API 미수행, Phase 5 영상·공개 링크·원격 CI 미완료를 명시. Docker도 "파일만 있고 빌드 미검증"으로 표기 |
| B. 보안·정직성 | Docker 비루트·비밀키 미포함·원격 모드 기본 off·로컬 토큰 한계 고지 필요 | Dockerfile `appuser`(uid 10001), CI 비밀키 없음·`ALLOW_REMOTE_LLM` 미설정, Compose 기본 `ALLOW_REMOTE_LLM=false`, README·HANDOFF에 별칭·토큰 한계 명시 |
| C. QA | 실행하지 않은 검증을 완료 체크하면 안 됨 | `tasks.md` Phase 5 항목은 미완료로 유지하고, Docker 빌드 실패 원인과 남은 작업을 이 문서에 그대로 기록. 검증된 것(fixture 평가·테스트·문서 수치)만 README에 수록 |

## 검증한 것 / 하지 않은 것

| 항목 | 결과 |
|---|---|
| `python -m pytest -q` | 108 passed (최종 A/B/C 보완 반영, `test_evaluation.py` 10개 포함) |
| `ruff format --check .` / `ruff check .` | 통과 |
| `python tools/generate_dataset.py --check` | `dataset_version=evidence-answer-lab-2026-12-26.1` 일치 |
| `python -m app.evaluate --report artifacts/evaluation_report.json --run-id fixture-baseline-20261226` | fixture 계약 검증 `passed=True` (Phase 4 보고서) |
| `openspec validate --all --strict` (CLI 2.4.2) | `change/build-evidence-answer-lab` 1 passed, 0 failed (미완료 태스크가 남아 있어 아카이브하지 않음) |
| `docker compose build` | **실패: Docker daemon 미실행(`npipe:////./pipe/dockerDesktopLinuxEngine` 없음). 이미지 빌드·컨테이너 실행 미검증** |
| 원격 CI | **미실행**: 로컬 git 저장소만 있고 원격 push/PR을 하지 않음 |
| 45~60초 실제 동작 영상 | **미제작** |
| 공개 링크·포트폴리오 카드 | **미공개**. 공개 URL 없음 |

## 통과 조건과 남은 작업

1. Docker Desktop/daemon이 있는 환경에서 `REVIEW_TOKEN=<로컬 데모 토큰> docker compose up --build`(Compose는 `127.0.0.1:8000` 바인딩,
   토큰 필수, `ALLOW_REMOTE_LLM=false`) → `healthy`, 시드 32질문, 컨테이너 안에서 fixture 평가 `passed=True`를 실제로 확인하고
   이 문서·README를 갱신한다.
2. 원격 저장소에 push 후 CI 워크플로가 실제로 성공하는지 확인하고 실행 링크·날짜를 기록한다.
3. 실제 브라우저 키보드·모바일 화면·스크린리더 확인(Phase 2 미완료 항목)과 45~60초 영상을 제작·검토한다.
4. 위 증거가 생기기 전에는 공개 링크·영상·"검증 완료" 문구를 README나 포트폴리오에 넣지 않는다.
