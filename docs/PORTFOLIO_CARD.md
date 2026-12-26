# Evidence Answer Lab — 포트폴리오 카드 초안

**한 줄 소개:** 합성 한국어 업무 문서에서 답변 초안을 만들고, 문장별 원문 위치·문맥·정책 버전을 확인한 뒤 사람이 승인하거나 보류하는 검토 도구.

**구현:** FastAPI·SQLite·서버 렌더링 UI, 결정론적 fixture 기본 경로, 선택적 원격 LLM 예산 원장, 질문 항목별 HOLD 사유, digest 결속 판정·감사 기록.

**확인된 증거 (2026-12-26):** 합성 문서 16건·질문 32건. 로컬 테스트 121건 통과. Docker 이미지 빌드·healthy·시드 16/32 확인. 컨테이너 내부 fixture 평가 16건 `passed=True`와 별도 검산 `verified=True`. 로컬 Chromium에서 키보드·모바일·오류·HOLD 화면 11개 점검 통과. [실제 화면 데모 영상](media/phase5-demo.webm) 54.92초. [GitHub Actions 성공 run](https://github.com/junwoo1206112/llm-evidence-answer-la/actions/runs/51965329977)에서 format/lint·자료·테스트·fixture 평가/검산과 산출물 업로드 확인.

**해석 범위:** fixture 수치는 게이트 계약 검증이며 실제 LLM 품질 수치가 아니다. 자료는 모두 합성이며 gold는 작성자 자체 대조다. 실제 원격 API 호출, 스크린리더 수동 확인, 공개 앱 배포는 아직 수행하지 않았다.

**공개 코드 저장소:** [junwoo1206112/llm-evidence-answer-la](https://github.com/junwoo1206112/llm-evidence-answer-la). 실행 가능한 공개 앱 URL은 없다.
