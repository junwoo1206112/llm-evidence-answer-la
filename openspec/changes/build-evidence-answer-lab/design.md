# 설계

## 구성

`Web UI → FastAPI → SQLite`가 상태를 소유한다. `retriever`는 버전이 고정된 합성 문서에서 후보를 찾고 `provider`가 구조화 제안을 만든다. `gate`는 원문 span·문서 버전·질문 항목·정책 충돌·형식을 검사한다. `review`는 서버가 검증한 동일 제안 해시에 대해 사람 판정을 기록한다. `evaluation`은 저장된 run을 읽어 결과를 계산한다. 모델과 검색 문서는 DB 상태를 직접 바꾸지 못한다.

Phase 5 재현 증거는 Docker 이미지 빌드, 컨테이너 health와 시드 건수, 컨테이너 내부 fixture 평가, 브라우저 동작 영상의 실제 파일·길이, 원격 CI 실행 URL을 별도 기록한다. 로컬 확인과 원격 CI를 같은 완료 상태로 합치지 않는다. 모바일 표는 표 내부에서 가로 스크롤되도록 하고 읽을 수 있는 열 너비를 유지한다.

## 데이터 계약

fixture 평가 run manifest에는 `pyproject.toml` 해시와 Python·OS 식별자를 함께 저장한다. 보고서 공개 전 별도 표준 라이브러리 검증 도구가 보고서·manifest의 run 결속, 파일 해시, 원시 사례 기반 주요 지표의 분자·분모·값을 독립 계산한다. 검증 기록에는 두 산출물의 경로와 SHA-256을 남긴다. 이 검증은 원시 사례의 진실성이나 실제 LLM 품질을 보증하지 않는다.

- `Document(id, version, text, sha256, category, effective_date?)`: 합성 문서. 보안·정책 평가용 문서는 필요한 메타데이터 누락도 평가 사례로 둔다.
- `Question(id, text, subquestions[])`: 복수 질문의 각 항목을 별도로 판정한다.
- `Proposal(id, question_id, provider_mode, model_id, answer_sentences[], status, reasons[], input_digest)`: 각 답변 문장은 `text`, `source_document_id`, `source_version`, `start`, `end`, `excerpt`를 가진다.
- `Review(proposal_id, reviewer_alias, verdict, reason, proposal_digest, document_digest, created_at)`: 승인/반려의 근거. 실제 신원 인증 여부는 별도 표시한다.
- `AuditEvent(seq, event_type, payload_digest, created_at)`: 생성·게이트·검토·상태 변경. SQLite 내부 기록만으로 변조 방지를 보장하지 않는다.
- `EvalRun(run_id, code_sha, dataset_sha, prompt_sha, provider_mode, model_id, model_version_or_snapshot, token_usage, estimated_cost, started_at)`: fixture와 원격 모드를 섞지 않는다.

## 상태 전이

브라우저 폼의 same-origin 검사에서 `Referrer-Policy: no-referrer`가 만든 `Origin: null`은 `Sec-Fetch-Site: same-origin`이 함께 있을 때만 허용한다. Fetch Metadata가 없거나 `cross-site`이면 거부하고, 구체적인 Origin이 있을 때는 Host와 비교한다. 이는 공유 로컬 검토 토큰을 개별 신원 인증으로 바꾸지 않는다.

`NEW → PROPOSED → PENDING_REVIEW → APPROVED | REJECTED` 또는 `NEW/PROPOSED → HOLD`. 게이트 실패와 제공자 오류는 HOLD다. HOLD는 수정된 새 제안과 재검증 없이는 승인할 수 없다. 질문·문서·프롬프트·제안이 바뀌면 기존 승인 digest가 맞지 않아 무효다. 한 제안에 중복 검토 요청이 오면 멱등키로 동일 결과를 반환하거나 충돌을 명시한다.

권장 MVP 계약: 질문 항목 중 `UNSUPPORTED`·`UNCERTAIN`이 하나라도 있으면 전체 제안은 `HOLD`이며, 화면에는 답할 수 있는 항목과 보류 항목을 모두 표시한다. `HOLD`에서는 사유 확인과 새 제안 생성만 허용한다. 판정 시 현재 문서·질문·제안 digest 재검사, 상태 전이, 감사 사건 쓰기를 한 SQLite 트랜잭션에 묶는다. 검토 요청의 멱등키는 제안 ID와 요청 본문 digest에 결속한다. 동시 승인·반려 중 하나만 성공한다.

## 최소 API

`POST /questions`, `POST /questions/{id}/proposals`(기본 fixture), `GET /proposals/{id}`, `POST /proposals/{id}/reviews`, `GET /proposals/{id}/events`, `GET /evaluation/runs/{id}`, `GET /health`. 모든 변경 API의 본문은 Pydantic으로 검증한다. 원격 provider는 기본 off이며 서버 설정과 요청 예산 양쪽이 켜져야 한다. 임의 base URL·리다이렉트·프록시는 허용하지 않는다.

시연 흐름은 서버에 미리 적재한 합성 질문을 선택하고 검색 후보 문서와 버전을 확인한 뒤 제안을 생성한다. 따라서 질문 목록·문서 후보 조회 API를 추가한다. 검토 변경 API에는 로컬 설정의 검토 권한이 필요하며, `reviewer_alias`는 표시용이다. 이 로컬 권한은 실사용자 신원 인증을 주장하지 않는다.

## 안전과 비용

원격 API 키는 환경 변수에서 읽고 로그·감사·평가 파일에 저장하지 않는다. 허용 모델, 요청당 토큰, run당 최대 요청 수·추정 비용 상한, 타임아웃, 동시 호출 수를 설정한다. 한도 초과·429·5xx·타임아웃·비정상 JSON은 명확한 HOLD 사유로 기록한다. retry는 제한 횟수, 멱등성과 비용 재집계를 먼저 검증한다. 외부 API 가격은 실행 당일 제공자 원문을 확인해 평가 manifest에 기록한다.

원격 요청 전 run별 요청 수와 최대 추정 비용을 원자적으로 예약한다. 타임아웃처럼 실제 청구 여부가 불명확하면 예약을 자동 반환하지 않고 불확실 비용으로 기록한다. 재시도도 별도 요청으로 예약하며, 예약 실패 시 외부 호출 없이 `HOLD`한다.

후속 보강: 원격 입력 상한과 출력 토큰 상한을 별도 설정으로 검증하고, 동시 전송 슬롯을 원장 또는 명시적 로컬 제한으로 관리한다. 예약 후 실패한 제안은 확정 비용 0으로 표시하지 않으며, 예약 금액·청구 미확정 상태를 run 원장과 연결한다. 입력 상한·동시성 한도는 오프라인 transport 테스트를 통과한 뒤 실제 호출에 사용한다.

## 관련성의 한계

span 일치는 허위 위치를 막는 형식 검증일 뿐 답변의 진실성을 증명하지 않는다. 검토 UI는 전후 문단·원문 링크·질문 항목별 지원 여부를 표시한다. 상충/누락 메타데이터의 자동 탐지가 불가능한 경우는 `UNCERTAIN_CONTEXT`로 HOLD하고 사람의 이유를 남긴다. 검색되지 않은 문서가 없음을 주장하지 않는다.

평가 공개 시 현재 코드 SHA뿐 아니라 의존성·실행 환경 식별자와 원시 사례 보관 위치를 기록한다. 같은 집계 함수를 다시 실행한 검사는 내부 일치 확인으로만 표현한다.

원격 소표본 runner는 실행 전에 잠긴 eval 질문 ID와 run ID를 명시적으로 받아 fixture runner와 별도 보고서·manifest를 만든다. 서버의 동일 원격 provider와 예산 원장을 사용하고, 설정된 요청 수·비용 한도를 초과하는 사례 수는 첫 호출 전에 거부한다. 모델·버전, 토큰, 예약/확정/불확실 비용, 지연, HOLD 사유를 사례별로 남긴다. 잠긴 평가의 최소 분모 미달 시 품질 합격 여부는 N/A로 표시하며 fixture 지표와 합치지 않는다.

## 선택 확장: 모델 서빙

별도 FastAPI 서비스로 작은 공개 모델 또는 결정론적 분류기를 `/predict`에 제공하고 Docker로 실행한다. 모델 ID·학습/평가 자료·버전·시작 지연·p50/p95 응답 시간·오류율을 측정한다. 이 서비스는 문서 답변 모델을 대체하지 않으며 MVP와 평가 결과를 섞지 않는다. Kubernetes는 별도 검증 전까지 범위 밖이다.
