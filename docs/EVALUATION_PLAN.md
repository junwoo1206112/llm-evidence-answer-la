# 고정 평가 계획 — 실행 전 초안

이 문서는 수치가 아니다. Phase 0에서 정답표와 수용 기준을 잠근 뒤 구현·모델 실행을 시작한다.

## 사례 구성

- 지원되는 단일 질문, 서로 다른 출처가 필요한 복수 질문, 일부만 지원되는 질문.
- 앞 문장의 적용 조건이 중요한 답변, 금액·날짜·부정문, 오래된 정책과 새 정책의 상충.
- 원문 span 불일치, 문서 버전 변경, 검색 결과에 없음, 메타데이터 없음, 프롬프트 주입.
- 제공자 타임아웃·429/5xx·잘못된 JSON·빈 답변, 명백히 지원되는데 HOLD하는 과잉 보류.

## 기록 단위

각 사례에 `case_id`, 질문 항목, 문서/정책 버전, 기대 상태·HOLD 사유, 정답 출처, 검토자/검토 날짜를 남긴다. 실행 run은 모드, 모델/버전, 프롬프트·코드·자료 SHA, 비용 한도, 실제 토큰·지연·응답, 게이트 이유, 사람 최종 판정과 오류를 기록한다. 평가셋 질문을 프롬프트 튜닝 중 열어본 경우 holdout이라고 부르지 않는다.

Phase 0 잠금 대상: 문서·정책군별 분리 목록, 유사 질문 점검 결과, 항목별 허용 출처 범위와 적용 조건을 보여 주는 주변 문단, gold 판정 불일치의 조정 기록. 독립 검토가 없으면 자체 작성 gold로 명시한다.

## 지표

질문 항목별 지원 판정, 출처 span 정확도, 근거 적합성 수기 판정, 기대 승인 성공률, 정답 HOLD recall/precision, 과잉 HOLD율, 무승인 APPROVED 수, p50/p95 지연, 요청·토큰·추정 비용. `fixture` 계약 통과율은 LLM 품질 지표가 아니다. 소규모 합성셋 결과는 실제 고객 성능이 아니다.

실행 전에 지표마다 판정 단위(항목/문장/제안/run), 양성 정의, 분자·분모, 제공자 실패·빈 답변·미정 판정 처리, 최소 사례 수와 목표값을 표로 고정한다. 분모가 0이면 `N/A`와 건수를 표시한다. 사례 수가 최소치에 못 미치면 비율로 합격 판정하지 않고 건수/분모를 공개한다. 근거 적합성은 span 일치와 별도 수기 판정이다.

## 공개 관문

안전 관문(무승인 승인 0, 버전 변경 후 승인 0, 키 노출 0)과 품질 관문(Phase 0에서 수치 확정)을 분리한다. 실패하면 모델/게이트 수정 뒤 **새 자료**로 재평가하고 이전 수치를 삭제하지 않는다. 독립 사람 검토가 없으면 자체 작성 gold로 표기한다.

보고서 재집계에는 사례별 원시 결과와 검색 후보, 호출 설정, 재시도 및 오류를 담은 run manifest를 사용한다. `fixture`와 원격 run의 분모와 판정은 따로 둔다.

## Phase 0 잠금 기록 (2026-12-26, 실행 전)

- 데이터셋: `dataset_version=evidence-answer-lab-2026-12-26.1`, `policy_version=policies-2026-12-26.1`
  - 문서 16건(개발 8, 평가 8), 질문 32건(개발 16, 평가 16), 유형별 케이스는 `fixtures/gold.json` 참조
  - 분리 규칙: 정책군 전체를 한 split에만 배정 — dev=`leave`, `expense`, `benefits`; eval=`security`, `onboarding`, `travel`
  - 교차 split 질문 Jaccard 최대 0.25, 동일 질문·타 문서 동일 문장 0건(`fixtures/split_check.json`). 같은 정책의 버전 문서가 공유하는 조항 문장은 버전 비교 목적으로만 허용한다.
  - gold는 작성자 1차·2차 자체 대조이며 **독립 외부 사람 검토가 아니다**(`self_reviewed_not_independent_human`).
- 잠금 파일: `fixtures/eval_lock.json` (manifest SHA-256, gold SHA-256, prompt SHA-256, 지표 단위·분모, 실패 처리, 최소 사례 수, 문턱값 포함)
  - 최소 사례: eval 12건 이상, 기대 HOLD 4건 이상, 기대 PENDING_REVIEW 4건 이상, 양성 사례의 gold 인용 8건 이상
  - `fixture` 평가는 **계약·게이트 검증**이지 LLM 품질 지표가 아니다. 원격 LLM run은 별도 run으로 기록한다.
  - 분모 0이면 `value=null`(N/A)로 보고하고 합격으로 해석하지 않는다. 최소 사례 미달이면 합격 판정하지 않는다.
- 품질 문턱값(잠금, `fixtures/eval_lock.json`): `status_match >= 1.0`, `reason_match >= 1.0`,
  `item_verdict_match >= 0.9`, `hold_recall >= 1.0`, `false_hold_rate <= 0.0`,
  `citation_span_validity >= 1.0`, `gold_citation_match >= 1.0`, `unauthorized_approved == 0`.
- 안전 관문(잠금): 무승인 승인 0, 버전·digest 변경 후 승인 0, 키 노출 0.
  - 이 중 fixture 평가 run이 측정하는 것은 `unauthorized_approved`뿐이며, 나머지는 이 run에서 평가하지 않음(`N/A`)으로 공개한다.
    승인 우회·stale digest·키 노출은 Phase 1/3 계약 테스트가 담당한다.
  - `gold_citations_supported_cases`는 양성(기대 PENDING_REVIEW) 사례의 기대 인용 수(현재 11)이며, 문턱값은 8 이상이다.
  - 기대 승인 성공률과 근거 적합성 수기 판정은 이번 fixture run에서 측정하지 않는다. 필요하면 별도 사람 검토·원격 run에서 기록한다.
- 지표 단위: 사례(질문)별 기대 상태·사유 집합, 항목별 지원 판정, 양성 사례 인용 문장의 span 유효성,
  양성 사례 gold 인용 일치, HOLD recall/precision, 과잉 HOLD율, 승인 위반 수, 제공자 실패 수.
- 실패 처리: 제공자 오류·빈 답변은 `HOLD`와 명시 사유로 기록하고 실패 목록·과잉 HOLD 분모에 포함한다.
  기준 미달 사례도 삭제하지 않는다.
