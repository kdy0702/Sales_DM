# 팀 R&R 및 기여 내역 (`docs/CONTRIBUTION.md`)

5명의 팀원이 각 모듈과 테스트, 루브릭 산출물을 1:1로 책임 분담하여 병렬 개발 및 독립 검증이 가능하도록 설계했습니다.

## 1. 5인 역할 분담 매트릭스

| 팀원 | 핵심 역할 | 담당 코드 | 담당 테스트 & 검증 | 담당 문서 |
|---|---|---|---|---|
| **팀원 1** | PM · JSON 데이터 설계 | `data/*.json`, `src/db.py` | `tests/test_db.py` (10개 거래처·12건 매출·미수금 집계 검증) | `docs/PRD.md` |
| **팀원 2** | 환율 · 역마진 방어 엔진 | `src/fx_engine.py` | `tests/test_fx_engine.py` (09:00 KST 규칙·주말/공휴일·API 폴백·P03 마진 검증) | 환율 정책 및 마진 방어 로직 |
| **팀원 3** | DM 가드레일 · PDF · 발송 | `src/dm_engine.py`, `src/pdf_generator.py` | `tests/test_dm_engine.py` (5중 가드레일·한글 PDF·KPI 2 12건 감사 검증) | DM 가드레일·PDF 명세 |
| **팀원 4** | AI 챗봇 · DM 문구 AI | `src/chatbot.py`, `src/dm_ai.py`, `src/llm_client.py` | `tests/test_chatbot.py` (4대 퀵질문·환율 인스코프·외부질문 차단·환각 검증) | `docs/PROMPT_LOG.md` |
| **팀원 5** | Streamlit UI · QA · 패키징 | `src/app.py`, `scripts/run_benchmark.py`, `setup_portable.bat`, `run_portable.bat` | 앱 헬스체크 및 E2E KPI 벤치마크 | `README.md`, `docs/TRD.md`, `docs/BENCHMARK.md`, `docs/CONTRIBUTION.md` |

## 2. 주요 트러블슈팅 이력
- **TS-001 (챗봇 이식 회귀 방어)**: 원본 레포(`sales-agent-automation`)의 `_OUT_OF_SCOPE_HINTS`에 포함된 `"환율"` 키워드로 인해 환율 질의가 거부되는 문제를 사전 탐지하여 `_IN_SCOPE_TERMS`로 이전 및 회귀 테스트(`test_quick_questions_and_fx_in_scope`) 추가.
- **TS-002 (고객 전환 시 편집 위젯 상태 잔존 방지)**: Streamlit `text_input`/`text_area`가 `customer_id` 변경 후에도 이전 고객 텍스트를 유지할 수 있는 문제를 `(customer_id, fx_rate, custom_note_version)` 복합 위젯 키로 해결.
