# fixtures — 합성 자료

이 디렉터리의 모든 문서·질문·gold는 `tools/generate_dataset.py`가 만든 **합성 자료**다.
실제 고객, 개인정보, 실제 회사 정책·계약 내용이 아니다. `fixtures/` 파일은 손으로 고치지 않고 생성기만 수정한다.

| 파일 | 내용 |
|---|---|
| `documents.json` | 합성 문서 16건(제목·버전·적용일·정책 키·본문·SHA-256·split) |
| `questions.json` | 질문 32건(하위 질문 포함, dev 16 / eval 16) |
| `gold.json` | 질문별 기대 상태·사유 코드·항목 판정·허용 출처·기대 인용 span·자체 검토 2회 기록 |
| `provider_proposals.json` | fixture provider가 반환하는 구조화 제안(의도적 오류 주입 포함) |
| `prompt_template.txt` | 원격/평가 프롬프트 계약(버전·해시 기록용) |
| `split_check.json` | 정책군 분리, 중복 질문·문장 검사, 교차 유사도 점검 기록 |
| `manifest.json` | 데이터셋 버전, 파일별 SHA-256·바이트 수, 집계 |
| `eval_lock.json` | 평가 실행 전 잠근 지표 단위·분모·실패 처리·최소 사례 수·문턱값·안전 관문 |

검사: `python tools/generate_dataset.py --check`
