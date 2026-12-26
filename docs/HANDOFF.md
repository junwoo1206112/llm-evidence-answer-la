# 인수인계 — Evidence Answer Lab

- 최신화: 2026-12-26
- 현재 상태: Phase 0~4 완료(로컬 검증). Phase 5는 Docker 이미지 빌드·healthy·컨테이너 내부 fixture 평가/독립 검산,
  Playwright Chromium 브라우저 점검, 54.92초 실제 화면 영상을 로컬에서 확인했다(`docs/reviews/phase-5-followup.md`).
  [원격 CI 성공](https://github.com/junwoo1206112/llm-evidence-answer-la/actions/runs/51965329977)과 공개 코드·영상 링크도 확인했다.
  공개 앱 배포와 스크린리더 수동 확인은 **미완료**다.
  Phase 3의 실제 외부 LLM API 호출은 하지 않았고, 원격 소표본 평가 runner는 오프라인 transport로만 검증했다. Phase 6은 별도 OpenSpec 변경이 필요해 시작하지 않았다.
- 원칙: 상태·홍보 수치는 실제 실행 증거가 있을 때만 바꾼다. fixture 평가는 계약 검증이지 LLM 품질이 아니다.
- Phase 4 후속: 현재 코드 fixture run `fixture-phase4-independent-20261226`의 보고서·manifest를
  `tools/verify_fixture_report.py`로 독립 검산했다(121 tests passed). 로컬 Git 제외 산출물 위치와 SHA-256은
  `docs/reviews/phase-4-independent-verification.md`에 기록했다. 이 Phase 4 run은 실제 원격 호출 증거가 아니다. Docker·원격 CI 증거는 Phase 5 후속 기록을 따른다.

## 지금 있는 것

- 합성 문서 16건·질문 32건(dev 16/eval 16)·gold·잠긴 평가 계획(`fixtures/`, `tools/generate_dataset.py`)
- FastAPI + SQLite 서버: `app/`
  - fixture/remote provider, 결정론적 게이트(`app/services/gate.py`), 검토·감사·멱등·digest(`app/services/review.py`)
  - 원격 선택 모드와 예산 원장(`app/services/providers/remote.py`, `app/services/budget.py`)
  - 서버 렌더링 UI(`app/api/pages.py`, `app/templates/`)
  - 잠긴 평가 CLI(`app/evaluate.py`)
  - 잠긴 eval 질문만 지정해 별도 원격 소표본 run을 만드는 CLI(`app/evaluate_remote.py`); 주입 transport 테스트만 완료, 실제 API 미호출
- 테스트: `tests/` 121 passed (2026-12-26, Python 3.12.10, Windows 11)
- 검토·평가 기록: `docs/reviews/phase-0.md`~`phase-5.md`, `docs/EVALUATION_PLAN.md`, `docs/PHASE_REVIEW.md`
- 평가 산출물(로컬 재생성, git 미추적): `artifacts/evaluation_report.json`, `artifacts/run_manifest_fixture-baseline-20261226.json`

## 반드시 지킬 계약

1. 자동 승인 없음. `APPROVED`/`REJECTED`는 `PENDING_REVIEW` 제안에 대한 로컬 검토 토큰 + 별칭 + 사유 + 현재 digest + 멱등키가 있는 판정으로만 기록된다.
2. `HOLD` 제안은 직접 승인·반려할 수 없다. 새 제안을 만들어 다시 게이트를 통과해야 한다.
3. 하위 질문이 하나라도 `UNSUPPORTED`/`UNCERTAIN`이거나 판정이 빠지면 제안 전체가 `HOLD`다.
4. 모든 답변 문장은 문서 ID·버전·문자 범위·원문 발췌가 현재 문서와 일치해야 한다. span 일치는 사실성 보증이 아니다.
5. 질문·문서·제안이 바뀌면 이전 digest로 승인할 수 없다. 판정·상태·검토 저장·감사 쓰기는 한 SQLite 트랜잭션이며 감사 실패 시 롤백한다.
6. `audit_events`·`reviews`는 append-only이며 DB 트리거로 UPDATE/DELETE를 막는다.
7. `reviewer_alias`는 인증이 아니고 `REVIEW_TOKEN`은 공유 로컬 권한이며 개별 사용자 인증·CSRF 방어가 아니다.
8. 실제 외부 LLM은 기본 비활성이며 `ALLOW_REMOTE_LLM=true` + 키 + 허용 모델 + 허용 base URL + 요청/토큰/비용·가격·타임아웃 예산이 모두 있어야 한다. 예산 원장 없이 호출하지 않는다.
9. 실제 개인정보·고객 문서·API 키를 Git에 넣지 않는다. `fixtures/*.json`의 잠긴 자료(문서·질문·gold·제안·manifest·lock)는 손으로 고치지 않는다.

## 검증 명령

```bash
python tools/generate_dataset.py --check
python -m pytest -q
python -m app.evaluate --report artifacts/evaluation_report.json   # 새 run_id로 실행. 기준선 보고서는 fixture-baseline-20261226
ruff format --check .
ruff check .
```

- 현재 로컬 검증: 121 passed, 데이터셋 16문서·32질문(dev 16/eval 16), fixture 평가 `passed=True`,
  `status_match=1.0`, `reason_match=1.0`, `hold_recall=1.0 (9/9)`, `false_hold_rate=0.0 (0/7)`, `citation_span_validity=1.0`.

## 로컬 UI 확인 절차

```powershell
$env:REVIEW_TOKEN="local-demo-review-token"
python scripts/seed_demo.py
uvicorn app.asgi:app --reload
# http://127.0.0.1:8000 → 질문 → fixture 제안 생성 → /ui/proposals/{id}에서 검토
```

## 미완료 / 다음 작업

1. **Phase 3 실제 API 호출(미수행):** 제공자 가격 출처를 실행 당일 확인하고 로컬 키·요청 수·비용 상한을 설정한 뒤 소수 호출로 구조화 응답,
   429/5xx, 타임아웃, 비정상 출력을 확인하고 별도 원격 평가 run으로 기록한다. fixture 수치와 합치지 않는다.
2. **Phase 2 수동 접근성 확인:** Chromium 자동 브라우저 키보드·모바일 검사는 통과했지만 스크린리더 수동 확인과 모바일 실기기 확인은 미수행이다.
3. **Phase 5 후속:** 공개 GitHub 저장소 `junwoo1206112/llm-evidence-answer-la`, 성공 CI run과 공개 영상이 있다. 공개 앱 배포 링크는 없다.
   Docker와 영상의 실행 증거는 `docs/reviews/phase-5-followup.md`, 포트폴리오 카드는 `docs/PORTFOLIO_CARD.md` 참조.
4. **Phase 6 모델 서빙(선택):** 별도 OpenSpec 변경 제안으로 `/predict` 계약·자료·측정 기준을 먼저 정한 뒤 진행한다.

## 다음 변경 절차

1. `README.md`, `openspec/changes/build-evidence-answer-lab/{proposal,design,spec,tasks}.md`, `docs/EVALUATION_PLAN.md`, 이 문서를 읽는다.
2. 계약이 바뀌면 spec → design → tasks 순서로 기록하고 기존 수용 기준을 낮추지 않는다.
3. 새 단계·수정은 `docs/reviews/phase-*.md`에 A/B/C 교차 검토와 실제 실행 증거를 남긴다.
4. 테스트·평가 수치를 바꾸면 `README.md`의 수치와 평가 문턱값/잠금을 함께 검토하고, 잠긴 평가셋을 조용히 수정하지 않는다.
