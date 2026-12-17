# 기술 설계 명세서 (TRD)

## 1. 시스템 모듈 경계
1. **`src/db.py` (JSON DB 레이어)**:
   - `customers.json`, `products.json`, `sales.json`, `templates_settings.json`, `dm_logs.json`을 로드하고 고객별 누적매출, 최근거래일, 고객구분(`매출 고객`/`비매출 고객`), DM 유형(`맞춤 DM`/`표준 제안서 DM`), 미발행·미입금 집계를 결정론적으로 산출.
2. **`src/fx_engine.py` (Daily 09:00 KST FX Lock 엔진)**:
   - 평일 09:00 KST 이후 → 당일 기준환율 1일 1회 스냅샷 고정(`fx_cache.json`).
   - 평일 09:00 KST 이전 / 주말 / 한국 공휴일 → 직전 영업일 기준 적용.
   - 무료 공개 API(`open.er-api.com` → `frankfurter.app`) 조회 실패 또는 오프라인 시 직전 캐시 → 기본 환율(`1,470원`) 순으로 자동 폴백하고 경고 배지 출력.
3. **`src/dm_engine.py` & `src/pdf_generator.py` (5중 가드레일 · PDF · 발송)**:
   - 발송 전 5개 규칙을 실시간 검증 및 `send_dm()` 내부 재검증(Defense-in-Depth):
     1. 법적 발송 자격 (`매출 고객` 183일 이내 거래 예외 OR 광고 수신 동의)
     2. 동의 유효기간 (`730일` 이내)
     3. 이메일 정규식 유효성
     4. 본문 공백 없음, 미치환 `{변수}` 0건, `(광고)` 접두어 및 `수신거부` 안내 포함
     5. 일일 발송 한도 (`90건` 미만)
   - ReportLab + 맑은 고딕(`malgun.ttf`) 기반 A4 1페이지 한글 제안서 PDF 생성 및 XML 특수문자 이스케이프.
   - 기본 `test_mode=True` 시뮬레이션 발송(`dm_logs.json` 기록) + SMTP 환경 변수 설정 시 PDF 첨부 실제 메일 발송.
4. **`src/dm_ai.py` & `src/chatbot.py` (AI 에이전트 워크플로)**:
   - `Sales Innovation`(`sales-agent-automation`)의 `chatbot.py` 아키텍처를 이식해 Neo4j/Qdrant 의존성을 제거하고 JSON DB 실측 근거 주입 구조로 경량화.
   - `NVIDIA_API_KEY` 존재 시 NVIDIA NIM(`nemotron-3.5-lightning-30b-a3b` → `llama-3.3-70b-instruct`) 호출, 미설정/장애 시 오프라인 결정론 엔진 자동 폴백.
   - `verify_dm_grounding()`으로 AI 생성 맞춤 문구의 미치환 변수·미확인 숫자 환각을 차단.
5. **`src/app.py` (Streamlit 2단 워크스페이스)**:
   - 좌측 2탭(`원클릭 DM 발송` / `발송 이력 & KPI 검증`) + 우측 상시 도킹 Sales DB AI 챗봇.
   - 위젯 키를 `(customer_id, fx_rate, custom_note_version)`으로 격리하여 고객 전환 시 이전 초안 누수 방지.

## 2. 향후 확장 설계: Google Sheets (`입력_거래처`) 실시간 동기화
1. **인증 및 보안 (`Service Account` 방식)**:
   - Google Cloud Service Account JSON 키를 Streamlit Secrets(`st.secrets["gcp_service_account"]`) 또는 `.env`에 보관하고, 시트에는 **읽기 전용(Viewer)** 권한만 부여(발송 이력 역기록 확장 시 해당 탭만 제한적 Editor 부여).
2. **동기화 어댑터 (`src/sheets_sync.py` 확장 예정)**:
   - `gspread` 또는 Google Sheets API v4로 `입력_거래처`·`상품_단가` 시트를 읽어 `src/db.py` 스키마(`customer_id`, `email`, `consent`, `consent_date`, `customer_type` 등)로 정규화 및 유효성 검증.
   - `@st.cache_data(ttl=300)` 5분 TTL 캐시와 수동 `🔄 지금 동기화` 버튼을 병행해 API 호출량 최소화.
3. **스냅샷 Fallback (`data/customers.json` 안전망)**:
   - 시트 조회 성공 시 로컬 `data/customers.json`에 atomic rename으로 최신 스냅샷 백업.
   - API 장애/오프라인 시 경고 배지와 함께 직전 백업된 JSON DB를 그대로 로드해 발송 가드레일·챗봇 기능을 100% 유지.
