## ADDED Requirements

### Requirement: EA-01 Grounded draft

시스템은 답변 문장마다 합성 문서 ID·버전·원문 문자 범위·발췌를 요구해야 한다(SHALL). 원문 일치만으로 사실성·관련성을 보장하거나 자동 승인해서는 안 된다(MUST NOT).

#### Scenario: Invalid source span

- **WHEN** 위치가 범위 밖이거나 문서 버전·발췌가 원문과 다르면
- **THEN** 제안은 `HOLD`가 되고 근거 실패 이유를 기록한다.

### Requirement: EA-02 Complete question review

시스템은 복수 질문의 각 항목을 `SUPPORTED`, `UNSUPPORTED`, `UNCERTAIN`으로 기록해야 한다(SHALL).

#### Scenario: Missing subquestion

- **WHEN** 제안이 질문 항목을 누락하거나 근거 없이 지원된다고 판정하면
- **THEN** 시스템은 완결 표시를 거부하고 `HOLD` 사유를 남긴다.

#### Scenario: Partially supported question

- **WHEN** 복수 질문 중 하나라도 `UNSUPPORTED` 또는 `UNCERTAIN`이면
- **THEN** 해당 항목과 이유를 표시하고 제안 전체를 `HOLD`로 두며 완결 답변으로 승인하지 않는다.

### Requirement: EA-03 Human verdict

서버는 `PENDING_REVIEW`의 검증된 제안에만 사람 승인·반려를 허용해야 한다(SHALL). 검토자 식별자와 사유가 필수다(MUST).

#### Scenario: Source changes during review

- **WHEN** 검토 중 원문·질문·제안이 변경되면
- **THEN** 이전 digest에 결속된 승인은 충돌로 거절된다.

#### Scenario: HOLD approval attempt

- **WHEN** 검토자가 `HOLD`를 직접 승인하려 하면
- **THEN** 서버는 UI 상태와 무관하게 요청을 거부한다.

#### Scenario: Concurrent or repeated verdict

- **WHEN** 동일 제안에 상충하는 검토가 동시에 도착하거나 같은 멱등키에 다른 본문이 재전송되면
- **THEN** 서버는 하나의 판정만 원자적으로 기록하고 나머지는 충돌로 거부한다. 같은 키·같은 본문은 최초 결과를 반환한다.

#### Scenario: Audit write fails

- **WHEN** 판정의 감사 사건 저장이 실패하면
- **THEN** 판정과 상태 변경도 함께 롤백한다.

#### Scenario: Unauthorized review

- **WHEN** 로컬 검토 권한이 없는 호출자가 별칭만 제출해 승인하려 하면
- **THEN** 서버는 승인을 거부하고 상태를 유지한다. 별칭은 인증된 신원으로 표시하지 않는다.

#### Scenario: Same-origin browser form with null Origin

- **WHEN** 브라우저가 `Referrer-Policy: no-referrer` 때문에 `Origin: null`을 보내되 `Sec-Fetch-Site: same-origin`인 로컬 폼을 제출하면
- **THEN** 서버는 같은 출처 요청으로 처리한다. `Sec-Fetch-Site`가 없거나 `cross-site`인 `Origin: null` 요청과 다른 출처 Origin은 거부한다.

### Requirement: EA-04 Provider isolation

기본 fixture 모드는 원격 요청을 해서는 안 된다(MUST NOT). 원격 LLM 모드는 명시적 설정과 비용 예산이 모두 필요하다(MUST).

#### Scenario: Provider unavailable or over budget

- **WHEN** 제공자가 오류·타임아웃을 반환하거나 요청이 예산을 초과하면
- **THEN** 시스템은 외부 후속 작업 없이 `HOLD`로 기록하고 키·원문을 로그에 남기지 않는다.

#### Scenario: Separate evaluation runs

- **WHEN** fixture와 원격 모델을 각각 평가하면
- **THEN** 모드·모델 버전·자료 버전을 가진 별도 run으로 저장하고 한 성능 수치로 합치지 않는다.

#### Scenario: Bounded remote sample

- **WHEN** 잠긴 평가셋에서 원격 API를 일부 사례에만 호출하면
- **THEN** 실행 전 선택한 사례 ID·run ID·요청 수·추정 비용·가격 출처를 기록하고, 선택 사례 수가 잠긴 최소 분모보다 작으면 품질 관문 합격 여부를 `N/A`로 남긴다. 성공·HOLD·제공자 실패 원시 사례와 미확정 비용을 보존한다.

#### Scenario: Concurrent budget reservation

- **WHEN** 남은 원격 요청 예산이 한 건인데 두 호출이 동시에 시작되면
- **THEN** 서버는 한 건만 예약·전송한다. 결과를 알 수 없는 타임아웃과 재시도도 한도에 반영한다.

#### Scenario: Failed call cost disclosure

- **WHEN** 예약 이후 원격 호출이 타임아웃·429·5xx 또는 비정상 응답으로 HOLD되면
- **THEN** 제안·run 보고서에서 비용이 0으로 확정된 것처럼 표시하지 않고 예약액과 청구 여부 미확정을 구별한다.

#### Scenario: Input and concurrency limits

- **WHEN** 원격 입력이 설정된 입력 한도를 넘거나 동시 호출 슬롯이 모두 사용 중이면
- **THEN** 서버는 추가 외부 호출을 시작하지 않고 명시적인 HOLD 사유를 기록한다. 출력 토큰 한도는 입력 한도로 표현하지 않는다.

### Requirement: EA-05 Locked evaluation and disclosure

평가 정답과 HOLD 사유는 실행 전에 고정해야 한다(SHALL). 성공·근거 오류·질문 누락·과잉 보류·제공자 실패·지연·비용을 분모와 함께 보고해야 한다(SHALL).

#### Scenario: Publish a report

- **WHEN** 평가 결과를 공개하면
- **THEN** 코드·자료·프롬프트·모델 버전 및 원시 실패 사례와 합성 자료의 한계를 함께 표시한다.

#### Scenario: Lock evaluation before execution

- **WHEN** 잠긴 평가셋을 실행하려 하면
- **THEN** 문서·정책군 단위 분리, 항목별 gold와 주변 문맥, 지표의 분모·실패 처리, 최소 사례 수 및 안전·품질 관문이 실행 전에 기록되어 있어야 한다. 기준 미달 사례도 원시 결과에 남긴다.

#### Scenario: Verify published figures

- **WHEN** 현재 코드의 평가 수치를 공개하면
- **THEN** 현재 코드·의존성 선언·Python/OS 식별자와 원시 사례·보고서·run manifest의 보관 위치를 기록하고, 기준선 run과 구분한다. 원시 사례에서 별도 구현으로 분자·분모를 재계산해 보고서와 대조하며 변조·누락 시 실패한다. 동일 집계 함수를 두 번 호출한 결과만을 독립 검증으로 명명하지 않는다.

### Requirement: EA-06 Optional model serving extension

모델 서빙 API는 MVP 이후 별도 변경으로만 추가해야 한다(SHALL).

#### Scenario: Claim model serving experience

- **WHEN** 모델 서빙 경험을 포트폴리오에 기재하려 하면
- **THEN** `/predict` 계약, Docker 실행, 모델 버전, 지연·오류 측정의 실제 증거가 있어야 한다.

### Requirement: EA-07 Submission evidence

Phase 5 완료 표시는 실제 Docker 실행, 원격 CI, 브라우저 시연 영상과 공개 위치를 확인한 뒤에만 해야 한다(SHALL).

#### Scenario: Reproducible submission

- **WHEN** 제출물을 완료로 표시하면
- **THEN** 컨테이너 health·합성 자료 시드·컨테이너 내부 fixture 평가, 원격 CI 실행 링크, 실제 화면의 45~60초 영상, 공개 링크를 각각 기록한다. 일부만 확인했으면 해당 항목만 완료로 적고 Phase 5 전체는 미완료로 남긴다.
