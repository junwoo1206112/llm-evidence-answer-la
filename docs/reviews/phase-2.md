# Phase 2 — 사람 검토 화면 (서버 렌더링 UI)

- 날짜: 2026-12-26
- 상태: **구현·자동 테스트 완료 / 수동 브라우저·스크린리더 확인은 미수행**
- 범위: Jinja2 서버 렌더링 페이지(`/`, `/ui/questions/{id}`, `/ui/proposals/{id}`, `/evaluation`), 문장↔출처 나란히 보기,
  주변 문단 강조, 항목별 판정·사유, HOLD 새 제안 경로, 판정 폼·감사 화면, 별칭/토큰 한계 고지, CSS 반응형
- 증거: `app/api/pages.py`, `app/templates/`, `app/static/style.css`, `tests/test_ui.py` (9 tests)

## A/B/C 교차 검토 반영

| 관점 | 지적 | 반영 |
|---|---|---|
| A. 제품 | HOLD 사유와 다음 행동이 화면에서 보여야 함 | HOLD 카드에 `HOLD 제안은 직접 승인하거나 반려할 수 없습니다`와 질문 화면의 새 제안 링크를 표시. 항목별 판정(지원/미지원/불확실)과 사유를 같은 표에 배치 |
| B. 보안 | 별칭을 인증처럼 보이게 하면 안 되고, 주입 문장·XSS가 화면에서 실행되면 안 됨 | `reviewer_alias`는 신원 인증이 아니고 로컬 검토 토큰도 개별 사용자 인증이 아님을 폼·푸터에 명시. Jinja 자동 이스케이프, 원문은 `<mark>`만 허용하고 나머지는 escape, CSP `default-src 'none'`, 스크립트 없음 |
| C. QA | HOLD 직접 승인 차단, 오래된 digest, 오류 메시지가 UI에서도 유지돼야 함 | UI 폼 경로에도 서버 검증을 그대로 통과시켜 403/409 시 `role="alert"`로 재렌더. 잘못된 토큰·stale digest·HOLD 폼 미노출·XSS escape·감사 3건을 테스트 |

## 화면 구성

- `/`: 합성 데이터 고지, 질문 목록(정책군·구분·하위 항목 수·최신 제안 상태), 검토 토큰 미설정 경고
- `/ui/questions/{id}`: 질문·하위 질문, 키워드 검색 후보(버전·적용일·점수·일치 토큰·발췌), fixture 제안 생성 버튼, 제안 이력
- `/ui/proposals/{id}`: 상태·provider·digest·비용·지연, 게이트 사유, 항목별 판정표, 문장↔출처 카드
  (문장, 연결 항목, 문서 제목·버전·적용일, 문자 범위, span 일치 배지, 인용, 전후 문단 `<mark>`), 판정 폼,
  판정 이력, append-only 감사 이력(payload 펼침)
- `/evaluation`: 최신 평가 run의 지표·대표 사례·한계(Phase 4 run이 없으면 실행 명령 안내)

## 실행 증거

| 검증 | 결과 |
|---|---|
| `python -m pytest -q` | 77 passed (`test_ui.py` 9개 포함) |
| UI 흐름 | 질문 페이지 → fixture 제안 생성 303 → 제안 상세에서 PENDING_REVIEW/HOLD·span·주변 문단 표시 |
| UI 판정 | 잘못된 토큰 403 재렌더, 정상 승인 303 → 승인됨·감사 3건, stale digest 409 재렌더 |
| XSS | `<script>` 질문 텍스트가 escape되어 DOM에 원문 그대로 나오지 않음 |

## 한계 / 남은 것

- 실제 브라우저 키보드 탐색·모바일 실기기·스크린리더 수동 확인은 하지 않았다. HTML 구조(`skip-link`, `scope`, `caption`,
  `aria-label`, `role=alert`)와 CSS 미디어 쿼리만 자동 테스트·코드로 확인했다.
- 별칭은 여전히 표시용이며 로컬 토큰은 공유 로컬 권한이다. 실제 사용자 인증·권한은 범위 밖이다.
