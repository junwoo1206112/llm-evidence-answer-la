# Ouroboros 인터뷰 기록 — Evidence Answer Lab 단계별 구현

- 날짜: 2026-12-26
- 주제: Evidence Answer Lab(`llm-evidence-answer-lab`)의 Phase 0~6을 기존 설계·OpenSpec에 따라 단계별 구현
- 모드: **Path B (MCP 없음)**. 외부 Ouroboros `interview` 스킬의 Path B 방식(사전 스캔, 소크라테스 질문,
  모호성 원장, Seed-ready Acceptance Guard, Restate gate)을 방법론으로 참고했다. 저장소 밖 경로는 기록하지 않는다.
- 응답 출처 표기: `[from-code]` 저장소 파일에서 직접 확인한 사실, `[from-user]`(위임) 사용자 요청이 부여한 범위,
  `[from-expert]` 위임 범위 안에서 A/B/C 역할·서브에이전트 검토로 정한 판단. 사람의 실시간 답변을 꾸며 내지 않는다.

## 초기 컨텍스트

사용자 요청: "이 프로젝트를 보고 아까 같은 구현 방식으로 페이즈 별로 진행."

- 대상: 현재 저장소(`llm-evidence-answer-lab`)의 기존 설계 문서·OpenSpec(`build-evidence-answer-lab`)·Phase 0~6 작업 목록.
- 방식: 직전 프로젝트에서 사용한 OpenSpec + Ouroboros Path B 인터뷰 + A/B/C 교차 검증 + 증거 기반 체크박스 + 단계별 커밋.
- 권한 경계: 실제 API 키·과금·데이터 전송이 필요한 외부 LLM 호출, 원격 push/배포, 공개 링크/영상은 사용자 승인·자원이
  없으므로 수행하지 않고 미검증으로 남긴다. Gate가 아닌 부분은 로컬에서 구현·검증한다.

## 사전 스캔 — `[from-code]` 사실

| # | 확인한 사실 | 근거 |
|---|---|---|
| F1 | 시작 시점 저장소에는 코드·데이터·테스트 없이 README, AGENTS, OpenSpec 제안·설계·스펙·작업 목록, 평가 계획, 설계 검토, 인수인계 문서만 있었다. | 저장소 파일 목록 |
| F2 | 작업 목록은 Phase 0(자료·gold·잠금·계약), Phase 1(결정론적 MVP), Phase 2(검토 UI), Phase 3(원격 LLM 선택), Phase 4(잠긴 평가), Phase 5(제출물), Phase 6(선택 확장)로 되어 있고 모두 미완료였다. | `openspec/changes/build-evidence-answer-lab/tasks.md` |
| F3 | 스펙은 EA-01(문장별 근거 span), EA-02(하위 질문별 지원 판정·전체 HOLD), EA-03(사람 판정·digest·동시성·감사 원자성·로컬 권한), EA-04(provider 격리·예산), EA-05(잠긴 평가·공개), EA-06(선택 모델 서빙)을 요구한다. | 같은 `specs/answer-review/spec.md` |
| F4 | Phase 0 작업 목록은 정책군 단위 split, gold 2회 검토, 적용 조건·주변 문단·허용 출처·불일치 조정 기록, 지표 단위·분모·최소 사례·품질 관문 사전 잠금을 추가로 요구한다. | 같은 `tasks.md`, `docs/EVALUATION_PLAN.md`, `docs/PHASE_REVIEW.md` |
| F5 | 실제 외부 LLM API 호출은 API 키·비용·데이터 전송 책임 결정이 필요하고, Docker Desktop/daemon은 이 환경에서 실행 중이지 않았다. | 환경 확인 |
| F6 | `openspec` CLI가 PATH에 없어 공식 2.4.2 바이너리를 임시 폴더에 받아 검증에 사용할 수 있었다. | OpenSpec CLI `validate --all --strict` 실행 |

## 소크라테스 질문과 결정 (Refine gate)

| # | 질문 | 경로 | 결정 | 근거 |
|---|---|---|---|---|
| Q1 | 기존 프로젝트 코드·수치를 재사용하는가? | `[from-code]` | 아니다. 새 합성 데이터·새 gold·새 테스트·새 평가 수치만 만든다. | README 구분표, AGENTS |
| Q2 | 어느 Phase까지 이번에 진행하는가? | `[from-user]` 위임 + `[from-code]` | Phase 0~4는 로컬에서 완전 구현·검증. Phase 5는 가능한 산출물(Docker/CI 파일·README·HANDOFF)만 만들고 실행 증거가 없는 Docker 빌드·원격 CI·영상·공개 링크는 미완료로 둔다. Phase 6은 별도 OpenSpec 변경 전 시작하지 않는다. | F2, F5 |
| Q3 | 실제 외부 LLM API 호출을 하는가? | `[from-user]` 위임 경계 | 하지 않는다. Phase 3은 원격 어댑터·예산 원장·실패 HOLD 계약을 구현하고 주입 transport 오프라인 테스트로 검증하되, 실제 호출 태스크는 미완료로 남긴다. | F5, `docs/REMOTE_PROVIDER.md` |
| Q4 | 데이터 규모와 분리는? | `[from-code]` | 합성 문서 16건(dev 8/eval 8), 질문 32건(dev 16/eval 16). 정책군 전체를 한 split에만 배정하고 질문·문장 복제와 교차 유사도(Jaccard<0.5)를 검사한다. | F4, `fixtures/split_check.json` |
| Q5 | gold 검토는 독립 사람인가? | `[from-code]` | 아니다. 작성자 1차·2차 자체 대조로 고정하고 `self_reviewed_not_independent_human`·`independent_human_review: false`를 gold·보고서·README에 표시한다. | F4, `fixtures/gold.json` |
| Q6 | 평가 문턱값과 잠금은? | `[from-expert]` | 실행 전 `fixtures/eval_lock.json`에 지표 단위·분모·실패 처리·최소 사례·문턱값·안전 관문을 기록하고 manifest·gold·prompt 해시를 묶는다. 변조 시 평가를 거부한다. | F4, Phase 0 |
| Q7 | 원격 모드 안전 경계는? | `[from-code]` | 기본 off. `ALLOW_REMOTE_LLM`·키·허용 모델·허용 base URL·요청/토큰/비용/가격/타임아웃 예산이 모두 필요. 예산은 SQLite 원장으로 원자 예약하고 불확실 비용을 보존한다. 키는 저장·노출하지 않는다. | F3, EA-04 |
| Q8 | Docker·CI가 이 환경에서 실행되지 않으면? | `[from-expert]` | 파일만 작성하고 "빌드·실행·원격 CI 검증 완료"라고 쓰지 않는다. 실패 원인과 남은 명령을 `phase-5.md`에 남기고 체크박스는 미완료로 둔다. | F5 |
| Q9 | OpenSpec 변경을 아카이브하는가? | `[from-code]` | 아니다. Phase 3 실제 호출·Phase 5·6 미완료 태스크가 남아 있으므로 active change로 두고 `openspec validate --all --strict`만 통과시킨다. | F2 |

## 모호성 원장 (Ambiguity ledger)

| 트랙 | 초기 모호성 | 결정 후 상태 | 남은 위험 |
|---|---|---|---|
| 범위 | 어느 Phase까지 가능한가 | Phase 0~4 완료, Phase 5 부분, Phase 6 미시작 | 실제 API 호출·Docker 실행·영상·공개 링크는 미검증 |
| 데이터 | 규모·분리·gold 신뢰도 | 16문서/32질문, 정책군 분리, 자체 검토 2회 명시 | 소표본·독립 검토 부재 한계 |
| 게이트 | HOLD·불확실 항목·충돌 처리 | 하위 항목 하나라도 미지원/불확실/누락이면 전체 HOLD, 버전·충돌·메타데이터 사유 코드 기록 | span 일치는 사실성 보증 아님 |
| 동시성 | 동시 판정·멱등·감사 실패 | `BEGIN IMMEDIATE` + 상태 조건부 UPDATE + 감사 실패 롤백, 멱등키 본문 digest 결속 | SQLite 단일 프로세스 전제 |
| 권한 | 별칭만으로 승인 가능한가 | 로컬 검토 토큰 필수, 별칭은 표시용, 한계 명시 | 실제 사용자 인증·CSRF 방어 아님 |
| 원격 비용 | 예산·타임아웃·재시도 | 원자 예약, 불확실 비용 보존, 재시도 별도 예약, 실패 HOLD | 실제 제공자 가격·행동 미검증 |
| 제출물 | Docker/CI/영상/공개 | 문서·파일만 있고 실행 증거 없는 항목은 미완료 | 공개 전 실제 실행 필요 |
| OpenSpec | 아카이브 시점 | 미완료 태스크가 있어 active 유지, strict 검증 통과 | 완료 후 아카이브 필요 |

## Refine된 결정 요약

- **Decision:** 기존 설계와 OpenSpec을 바꾸지 않고 Phase 0~4를 구현·검증하며, Phase 5는 가능한 산출물만 만들고 미검증 항목을 숨기지 않는다.
- **Reasoning:** 프로젝트의 성공 기준은 구현 완료가 아니라 검증 가능한 기록이며, 없는 외부 호출·Docker 실행·공개를 주장하면 안 된다.
- **Constraints:** 합성 데이터만, 외부 LLM 기본 off, 자동 승인 금지, HOLD 직접 승인 금지, append-only 감사, fixture 수동 수정 금지, 잠긴 평가 문턱값·자료 해시 불변.
- **Out of scope:** 실제 외부 LLM API 호출(키·비용 승인 필요), Phase 6 모델 서빙, 원격 push/CI, 데모 영상, 공개 배포, 실제 사용자 인증.
- **Codebase context:** F1~F6 및 구현 후 `app/`, `tests/`, `fixtures/`, `docs/`·`docs/reviews/phase-*.md`.

## Seed-ready Acceptance Guard

`closer`·`contrarian`·`gap_hunter`를 A(제품·검토)·B(보안·신뢰성)·C(QA·평가)에 매핑해 구현 후 읽기 전용으로 검토했다.

| 관점 | 초기 판정 | 핵심 지적 | 반영 |
|---|---|---|---|
| A. 제품·검토 | 조건부 통과 | HANDOFF의 Docker 완료 과장, HOLD 막다른 길·반복 fixture 제안, 문장별 사유 미표시, 토큰 미설정 폼, 원격 평가 과장 | HANDOFF 정정, HOLD 문구·원격 새 제안 선택, 문장별 사유 카드, stale 통과 문구 수정, 토큰 미설정 폼 숨김, 원격 평가 runner 미구현 명시 |
| B. 보안·신뢰성 | 조건부 통과 | 안전 관문 하드코딩, 원격 비용 정산 한도 미강제, 예약 추정이 입력 토큰 무시, 비정상 usage 500, 누락 문서 ID 오표시 | 측정/미측정 관문 분리 공개, 정산 한도 강제·불확실 비용 보존, 보수적 예약 비용, usage 오류 `PROVIDER_BAD_OUTPUT` HOLD, 문서 ID 전달 |
| C. QA·평가 | 조건부 통과 | 기준선 artifact run/코드 해시 불일치, 제공자 실패가 게이트 사유로 둔갑, 잠금 문턱값 변조 미탐지, 분모 0 건수 지표 0.0, 원격 평가 runner 부재 | 코드 동결 후 기준선 run 재생성, 제공자 실패 `PROVIDER_*` 기록·실패 테스트, 잠금 앵커·변조 테스트, 분모 0 `null` 처리, 원격 평가 runner 미완료 태스크 명시 |

- **closer:** 조건부 `seed_ready` → High 지적을 반영하고 로컬 검증을 통과한 뒤 통과 판정. 다만 Phase 3 실제 호출·Phase 5 미검증 항목은
  완료로 주장하지 않고 tasks에 미완료로 남긴다.
- **contrarian:** "실제 API 키 없이 원격 평가 runner를 만들어 수치를 내는가?" → 기각. 검증되지 않은 원격 수치·비용 주장을 만들지 않기 위해
  runner 미구현을 명시하고 fixture 평가만 공개한다. "Docker daemon 없이 컨테이너 검증을 주장하는가?" → 기각. 파일만 작성하고 미검증으로 표시한다.
- **gap_hunter:** 잠금 문턱값 앵커, 원격 후보 문서 전체 본문 전달, 비용 초과 정산 차단, 비정상 usage·408·OSError 경로, 분모 0 건수 지표,
  토큰 미설정 UI를 추가로 찾아 반영했다.
- 상세 기록: `docs/reviews/final-cross-review.md`

## Restate gate

> **goal:** Evidence Answer Lab의 Phase 0~4를 기존 OpenSpec 계약대로 구현·로컬 검증하고, Phase 5는 실행 증거가 있는 것만
> 통과로 표시하며 미검증 항목(실제 외부 LLM 호출, Docker 빌드·실행, 원격 CI, 영상, 공개 링크, Phase 6)을 숨기지 않는다.

## Seed 요약

- 산출물: `app/`, `tools/generate_dataset.py`, `fixtures/`(합성 16문서·32질문·gold·lock), `tests/` 107개,
  `docs/reviews/phase-0.md`~`phase-5.md`, `docs/HANDOFF.md`, `docs/REMOTE_PROVIDER.md`, `README.md`, Docker/CI 파일.
- OpenSpec: `change/build-evidence-answer-lab` strict 검증 통과, 미완료 태스크가 남아 아카이브하지 않음.
- 남은 수용 작업: Phase 2 수동 접근성 확인, Phase 3 실제 API 소수 호출, Phase 5 Docker/원격 CI/영상/공개, Phase 6 별도 제안.

◆ phase-5 partial → next: 실제 API 키·Docker daemon이 준비되면 Phase 3 실제 호출과 Phase 5 Docker/CI 검증을 이어서 수행
