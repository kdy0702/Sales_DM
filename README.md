# Sales DM Copilot

**환율 자동 반영 원클릭 B2B DM 발송 대시보드 & Sales DB AI 어시스턴트**

기존 Google Sheets 기반 영업DB(`영업DB_입력` / `영업DB_관리`)의 복잡한 12개 탭과 수동 워크플로를 과감히 덜어내고, **드롭다운 고객 선택 → 09:00 KST 기준환율 자동 반영 → 5중 법적·형식 가드레일 검증 → PDF 제안서 생성 및 원클릭 DM 발송 + Sales DB AI 챗봇**만 남긴 경량 실무 플랫폼입니다.

---

## 1. Quickstart

### 일반 실행 (3줄)
```bash
pip install -r requirements.txt
pytest -v
streamlit run src/app.py
```

### Windows Portable 실행 (Python 미설치 PC 지원)
```bat
setup_portable.bat
run_portable.bat
```

### 선택 환경 변수 (`.env` 또는 Streamlit Secrets)
- `NVIDIA_API_KEY`: NVIDIA Build NIM Live AI (`nemotron-3.5-lightning-30b-a3b`, `llama-3.3-70b-instruct` 폴백) 활성화. 미설정 시 오프라인 결정론 엔진으로 자동 폴백.
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM`: 설정 시 테스트/실제 수신자에게 PDF 첨부 메일 실제 발송. 미설정 시 시뮬레이션 발송 + `data/dm_logs.json` 기록.

---

## 2. 핵심 아키텍처 & KPI 2종

```
[Local JSON DB: data/*.json]
        │
        ├──► [src/db.py] : 거래처·상품·매출·미수금 집계 및 DM 로그 영속화
        ├──► [src/fx_engine.py] : Daily 09:00 KST 기준환율 고정 + 폴백 + 역마진 방어 계산
        ├──► [src/dm_engine.py & pdf_generator.py] : 5중 가드레일 + 한글 PDF + 원클릭 발송
        ├──► [src/dm_ai.py & chatbot.py] : NVIDIA NIM + 오프라인 결정론 폴백 + 수치 환각 검증
        └──► [src/app.py] : 좌측 원클릭 DM/KPI 검증(2탭) + 우측 상시 도킹 AI 챗봇
```

| KPI | 목표 | 검증 방법 |
|---|---|---|
| **KPI 1** | 고객 1건당 환율 반영 단가 산출 및 DM 발송 소요 시간 단축 | 기존 600초(10분) 대비 30초 이내 (자동 파이프라인 < 1초) · `scripts/run_benchmark.py` |
| **KPI 2** | 환율·단가 오기입 및 미동의 고객 오발송 오류율 **0%** | 5중 가드레일 + AI 문구 검증 + 12건 자동 자가검증 (`run_kpi2_audit`) |

---

## 3. 팀원 5인 역할 분담 (R&R)

| 역할 | 담당 모듈 및 테스트 | 담당 문서 |
|---|---|---|
| **팀원 1 (PM · 데이터)** | `data/*.json`, `src/db.py`, `tests/test_db.py` | [docs/PRD.md](docs/PRD.md) |
| **팀원 2 (환율 · 단가 엔진)** | `src/fx_engine.py`, `tests/test_fx_engine.py` | 09:00 KST 기준환율·역마진 방어 설계 |
| **팀원 3 (DM 가드레일 · PDF)** | `src/dm_engine.py`, `src/pdf_generator.py`, `tests/test_dm_engine.py` | 5중 가드레일·PDF 견적서 명세 |
| **팀원 4 (AI 챗봇 · 문구 생성)** | `src/chatbot.py`, `src/dm_ai.py`, `src/llm_client.py`, `tests/test_chatbot.py` | [docs/PROMPT_LOG.md](docs/PROMPT_LOG.md) |
| **팀원 5 (대시보드 UI · QA · 배포)** | `src/app.py`, `scripts/run_benchmark.py`, `setup_portable.bat`, `run_portable.bat` | [docs/TRD.md](docs/TRD.md), [docs/BENCHMARK.md](docs/BENCHMARK.md), [docs/CONTRIBUTION.md](docs/CONTRIBUTION.md) |
