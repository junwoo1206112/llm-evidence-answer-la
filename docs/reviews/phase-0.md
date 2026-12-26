# Phase 0 — 자료·기준 잠금과 계약 고정

- 날짜: 2026-12-26
- 상태: **완료(자체 작성 gold, 독립 외부 사람 검토 없음)**
- 범위: 합성 문서 16건, 질문 32건(dev 16/eval 16), gold, fixture 제안, 평가 잠금, 도메인 계약과 무결성 테스트
- 증거: `fixtures/manifest.json`, `fixtures/gold.json`, `fixtures/eval_lock.json`, `fixtures/split_check.json`, `tools/generate_dataset.py`, `app/domain.py`, `tests/test_contracts.py`, `tests/test_dataset.py`

## A/B/C 교차 검토 (설계 검토 → Phase 0 반영)

`docs/PHASE_REVIEW.md`의 A(제품)·B(서버·보안)·C(평가·데이터) 관점을 Phase 0 작업에 적용했다.
독립 외부 전문가 3인의 검증이 아니라 저장소 안에서 역할을 나눈 자체 교차 검토다.

| 관점 | 지적 | Phase 0 반영 |
|---|---|---|
| A. 제품 | `HOLD`의 검토 동작과 일부 지원 질문의 최종 상태가 불명확 | `HOLD`는 새 제안으로만 다시 검토, 일부 `UNSUPPORTED`/`UNCERTAIN` 항목이면 전체 `HOLD`를 상태 계약(`app/domain.py`)과 gold에 고정 |
| B. 서버·보안 | 별칭만으로 승인 위험, 동시 판정·감사 원자성·멱등키·원격 예산 규칙이 빠짐 | `app/domain.py`에 금지 전이·검토 판정 매핑·오류 코드·reason 코드를 먼저 고정. 상세 동시성·예산은 Phase 1/3 계약 테스트로 이어감 |
| C. 평가·데이터 | gold 불일치 조정, 문서군 누출, 지표 분모·최소 사례 수가 열려 있음 | 정책군 단위 split(dev 3개 군/eval 3개 군), `split_check.json`(Jaccard 0.25, 중복 0), gold에 허용 출처·적용 조건·주변 문맥·불일치 조정 기록, `eval_lock.json`에 지표 단위·분모·실패 처리·최소 사례·문턱값 고정 |

## 데이터 구성

- 문서 16건: dev 8건(`leave` 3, `expense` 3, `benefits` 2), eval 8건(`security` 3, `onboarding` 3, `travel` 2).
- 질문 32건: dev 16건, eval 16건. 단일 지원, 복수 출처, 적용 조건·부정문, 금액·날짜,
  구버전/신버전, 부분 미지원, 부분 불확실, 하위 질문 누락, span 불일치, 버전 불일치,
  메타데이터 누락, 검색 미스, 프롬프트 주입, 정책 충돌 사례를 포함한다.
- 모든 문서·이름·금액·날짜는 합성이며 실제 고객·개인정보·계약 내용이 아니다.
- 프롬프트 주입 문장은 문서 본문에만 두고 명령으로 실행하지 않는다.

## 자체 검토 2회 기록

1. **1차 검토(작성자):** 질문별 기대 상태·사유 코드·허용 출처·인용 발췌가 문서 원문에 정확히 1회 존재하는지,
   일부 항목 미지원/불확실 시 전체 HOLD인지 확인했다.
2. **2차 대조(작성자):** fixture 오류 주입(span 이동, 버전 불일치, 하위 질문 누락 등)과 기대 사유 코드가 1:1인지,
   dev/eval 정책군이 겹치지 않는지, 동일 질문·타 문서 동일 문장이 없는지 확인했다.

- `independent_human_review: false`, `label: 자체 작성 gold(작성자 2회 대조, 독립 사람 검토 없음)`을
  `fixtures/gold.json`에 명시했다. 독립 검토를 받은 gold라고 주장하지 않는다.

## 실행 증거

| 명령 | 결과 |
|---|---|
| `python tools/generate_dataset.py` | 문서 16, 질문 32, 파일 8 생성 |
| `python tools/generate_dataset.py --check` | `evidence-answer-lab-2026-12-26.1 documents=16 questions=32 dev=16 eval=16` 일치 |
| `python -m pytest -q` (Phase 0 시점) | 12 passed (`test_contracts.py` 6, `test_dataset.py` 6) |

## 남은 위험

- gold가 자체 작성이므로 독립 사람 검토보다 약하다. 최종 보고서와 README에 이 한계를 계속 표시한다.
- 정책군 분리로 dev/eval 간 표현이 달라 실제 LLM의 일반화 난이도는 별도 원격 평가가 필요하다.
- Phase 1 이후 코드가 바뀌면 `fixtures/eval_lock.json`의 문턱값·데이터 해시를 조용히 바꾸지 않는다.
