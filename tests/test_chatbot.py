"""Unit tests for src/chatbot.py and src/dm_ai.py grounding and scope guardrails."""

from __future__ import annotations

from datetime import date

from src.chatbot import (
    SALES_DM_QUICK_QUESTIONS,
    _build_sales_db_evidence,
    answer_sales_dm_question,
)
from src.db import DEFAULT_DATA_DIR, load_all_data
from src.dm_ai import (
    DM_TONE_OPTIONS,
    _extract_allowed_numbers,
    refine_custom_message,
    verify_dm_grounding,
)
from src.fx_engine import calculate_product_pricing, compute_fx_trend_context

REF_DATE = date(2026, 12, 16)
FX_SNAPSHOT = {
    "rate_krw": 1550.0,
    "effective_date": "2026-12-16",
    "fixed_at_kst": "2026-12-16 09:00 KST",
    "basis_note": "당일 09:00 KST 확정 기준환율",
    "source": "테스트 스냅샷",
    "status": "simulated",
}


def test_quick_questions_and_fx_in_scope() -> None:
    db = load_all_data(DEFAULT_DATA_DIR)
    pricing = calculate_product_pricing(db["products"], 1550.0)

    for q in SALES_DM_QUICK_QUESTIONS:
        res = answer_sales_dm_question(
            question=q,
            db_state=db,
            fx_snapshot=FX_SNAPSHOT,
            pricing_rows=pricing,
            selected_customer_id="C01",
            offline=True,
            reference_date=REF_DATE,
        )
        assert res["in_scope"] is True
        assert res["used_live_llm"] is False
        assert len(res["answer"]) > 30

    # Regression check: "환율" MUST be in-scope (was out-of-scope in legacy Superstore chatbot)
    fx_res = answer_sales_dm_question(
        question="환율 올라서 수입 부품 단가 얼마야?",
        db_state=db,
        fx_snapshot=FX_SNAPSHOT,
        pricing_rows=pricing,
        offline=True,
        reference_date=REF_DATE,
    )
    assert fx_res["in_scope"] is True
    assert "1,550" in fx_res["answer"]
    assert "223,200" in fx_res["answer"]

    evidence_text, _, _ = _build_sales_db_evidence(
        db_state=db,
        fx_snapshot=FX_SNAPSHOT,
        pricing_rows=pricing,
        matched_customers=[],
        selected_customer_id="C02",
        reference_date=REF_DATE,
    )
    assert "고객 안내용 공식 판매단가 223,200원/박스" in evidence_text
    assert "내부 단위원가 186,000원/박스" in evidence_text
    assert "고정밀 센서 모듈" in evidence_text
    assert "클라우드 보안 라이선스" in evidence_text
    assert "누적 매출 상위 거래처 TOP 5" in evidence_text
    assert "세금계산서 미발행" not in evidence_text

    top_res = answer_sales_dm_question(
        question=SALES_DM_QUICK_QUESTIONS[3],
        db_state=db,
        fx_snapshot=FX_SNAPSHOT,
        pricing_rows=pricing,
        offline=True,
        reference_date=REF_DATE,
    )
    assert top_res["in_scope"] is True
    assert "다라유통" in top_res["answer"]


def test_out_of_scope_refusal_and_selected_customer_context() -> None:
    db = load_all_data(DEFAULT_DATA_DIR)
    pricing = calculate_product_pricing(db["products"], 1470.0)

    for oos_q in ("오늘 서울 날씨 어때?", "점심 맛집 추천해줘", "연차 신청 기준이 뭐야?"):
        res = answer_sales_dm_question(
            question=oos_q,
            db_state=db,
            fx_snapshot=FX_SNAPSHOT,
            pricing_rows=pricing,
            offline=True,
            reference_date=REF_DATE,
        )
        assert res["in_scope"] is False
        assert "지원합니다" in res["answer"]

    ctx_res = answer_sales_dm_question(
        question="이 고객 정보랑 최근 거래 알려줘",
        db_state=db,
        fx_snapshot=FX_SNAPSHOT,
        pricing_rows=pricing,
        selected_customer_id="C02",
        offline=True,
        reference_date=REF_DATE,
    )
    assert ctx_res["in_scope"] is True
    assert "다라유통" in ctx_res["answer"]


def test_dm_ai_refine_and_grounding_guard() -> None:
    db = load_all_data(DEFAULT_DATA_DIR)
    pricing = calculate_product_pricing(db["products"], 1550.0)
    c02 = db["customer_map"]["C02"]
    fx_with_trend = {
        **FX_SNAPSHOT,
        "trend": compute_fx_trend_context(1550.0, 1476.5, 1455.2),
    }
    allowed_nums = _extract_allowed_numbers(c02, pricing, fx_with_trend)

    for tone in DM_TONE_OPTIONS:
        refined = refine_custom_message(c02, pricing, fx_with_trend, tone=tone, offline=True)
        assert refined["grounding_passed"] is True
        assert refined["tone"] == tone
        assert refined["message"]
        ok, issues = verify_dm_grounding(refined["message"], allowed_nums)
        assert ok is True, f"Grounding failed for tone={tone}: {issues}"
        for forbidden in ("제안하세요", "안내해 보세요", "권유하기"):
            assert forbidden not in refined["message"]

    c_all_fx = {**c02, "main_products": "고정밀 센서 모듈, 클라우드 보안 라이선스"}
    fx_refined = refine_custom_message(c_all_fx, pricing, fx_with_trend, tone="환율 타이밍·발주 권유", offline=True)
    assert "고정밀 센서 모듈" in fx_refined["message"]
    assert "클라우드 보안 라이선스" in fx_refined["message"]

    ok_bad_var, issues_var = verify_dm_grounding("안녕하세요 {거래처명}님", [1550, 223200])
    assert ok_bad_var is False
    assert any("미치환" in i for i in issues_var)

    ok_bad_num, issues_num = verify_dm_grounding("오늘 특별 45% 파격 할인 적용", [1550, 223200])
    assert ok_bad_num is False
    assert any("근거 DB에 없는 수치" in i for i in issues_num)
