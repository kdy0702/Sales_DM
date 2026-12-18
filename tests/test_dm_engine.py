"""Unit tests for src/dm_engine.py guardrails, PDF generation, sending, and KPI 2 audit."""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

from src.db import DEFAULT_DATA_DIR, load_all_data
from src.dm_engine import build_dm_draft, run_kpi2_audit, send_dm, validate_dm_eligibility
from src.fx_engine import calculate_product_pricing
from src.pdf_generator import _build_proposal_sections, generate_proposal_pdf

REF_DATE = date(2026, 12, 16)
FX_SNAPSHOT = {
    "rate_krw": 1470.0,
    "effective_date": "2026-12-16",
    "fixed_at_kst": "2026-12-16 09:00 KST",
    "basis_note": "당일 09:00 KST 확정 기준환율",
    "source": "테스트 스냅샷",
    "status": "cached",
}


def test_guardrails_eligible_and_blocked_customers() -> None:
    db = load_all_data(DEFAULT_DATA_DIR)
    pricing = calculate_product_pricing(db["products"], 1470.0)
    templates = db["templates"]
    settings = db["settings"]

    # C01: Sales within 6 months -> eligible (맞춤 DM, T01) & manual T04 template override
    c01 = db["customer_map"]["C01"]
    d01 = build_dm_draft(c01, pricing, FX_SNAPSHOT, templates, settings)
    assert d01["template_id"] == "T01"
    d01_t04 = build_dm_draft(c01, pricing, FX_SNAPSHOT, templates, settings, template_id_override="T04")
    assert d01_t04["template_id"] == "T04"
    assert d01_t04["dm_type"] == "환율 연동 단가 안내 DM"
    assert d01_t04["subject"].startswith("(광고)")
    v01 = validate_dm_eligibility(c01, d01["subject"], d01["body"], 0, settings, REF_DATE)
    assert v01["eligible"] is True

    # C06: Non-sales public institution with valid consent -> eligible (T03) & custom_note supported in T02/T03
    c06 = db["customer_map"]["C06"]
    d06 = build_dm_draft(c06, pricing, FX_SNAPSHOT, templates, settings)
    assert d06["template_id"] == "T03"
    v06 = validate_dm_eligibility(c06, d06["subject"], d06["body"], 0, settings, REF_DATE)
    assert v06["eligible"] is True

    d06_t02_custom = build_dm_draft(
        c06, pricing, FX_SNAPSHOT, templates, settings, custom_note_override="커스텀 테스트 문구", template_id_override="T02"
    )
    d06_t03_custom = build_dm_draft(
        c06, pricing, FX_SNAPSHOT, templates, settings, custom_note_override="커스텀 테스트 문구", template_id_override="T03"
    )
    assert "커스텀 테스트 문구" in d06_t02_custom["body"]
    assert "커스텀 테스트 문구" in d06_t03_custom["body"]

    # C07: Non-sales without consent -> blocked
    c07 = db["customer_map"]["C07"]
    d07 = build_dm_draft(c07, pricing, FX_SNAPSHOT, templates, settings)
    v07 = validate_dm_eligibility(c07, d07["subject"], d07["body"], 0, settings, REF_DATE)
    assert v07["eligible"] is False

    # C08: Consent > 2 years -> blocked
    c08 = db["customer_map"]["C08"]
    d08 = build_dm_draft(c08, pricing, FX_SNAPSHOT, templates, settings)
    v08 = validate_dm_eligibility(c08, d08["subject"], d08["body"], 0, settings, REF_DATE)
    assert v08["eligible"] is False
    assert any("2년 경과" in r for r in v08["blocking_reasons"])

    # C09: Sales > 6 months ago & no consent -> blocked
    c09 = db["customer_map"]["C09"]
    d09 = build_dm_draft(c09, pricing, FX_SNAPSHOT, templates, settings)
    v09 = validate_dm_eligibility(c09, d09["subject"], d09["body"], 0, settings, REF_DATE)
    assert v09["eligible"] is False
    assert any("6개월 초과" in r for r in v09["blocking_reasons"])

    # C10: Invalid email -> blocked
    c10 = db["customer_map"]["C10"]
    d10 = build_dm_draft(c10, pricing, FX_SNAPSHOT, templates, settings)
    v10 = validate_dm_eligibility(c10, d10["subject"], d10["body"], 0, settings, REF_DATE)
    assert v10["eligible"] is False
    assert any("이메일 형식" in r for r in v10["blocking_reasons"])

    # Missing (광고) / missing unsubscribe / unresolved token / daily limit -> blocked
    v_bad_txt = validate_dm_eligibility(c01, "제목", "본문 {거래처명}", 0, settings, REF_DATE)
    assert v_bad_txt["eligible"] is False
    v_limit = validate_dm_eligibility(c01, d01["subject"], d01["body"], 90, settings, REF_DATE)
    assert v_limit["eligible"] is False


def test_pdf_generation_and_send_dm_logging(tmp_path: Path) -> None:
    tmp_data = tmp_path / "data"
    shutil.copytree(DEFAULT_DATA_DIR, tmp_data)
    (tmp_path / "outputs").mkdir()

    db = load_all_data(tmp_data)
    pricing = calculate_product_pricing(db["products"], 1550.0)
    c02 = db["customer_map"]["C02"]
    draft = build_dm_draft(c02, pricing, {**FX_SNAPSHOT, "rate_krw": 1550.0}, db["templates"], db["settings"])

    pdf_bytes = generate_proposal_pdf(c02, draft, pricing, {**FX_SNAPSHOT, "rate_krw": 1550.0}, db["settings"])
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 5000

    sections = _build_proposal_sections(c02, draft, {**FX_SNAPSHOT, "rate_krw": 1550.0}, db["settings"], issue_date=REF_DATE)
    joined_sections = "\n".join(str(v) for v in sections.values())
    for forbidden in ("<b>", "</b>", "(광고)", "수신거부", "예상 이익률", "맞춤 DM"):
        assert forbidden not in joined_sections
    assert FX_SNAPSHOT["source"] not in sections["fx_footnote"]
    assert "open.er-api.com" not in sections["fx_footnote"]

    c06 = db["customer_map"]["C06"]
    d06 = build_dm_draft(c06, pricing, FX_SNAPSHOT, db["templates"], db["settings"])
    sec06 = _build_proposal_sections(c06, d06, FX_SNAPSHOT, db["settings"], issue_date=REF_DATE)
    assert "첫 거래" in sec06["benefit_banner"]

    res = send_dm(
        customer=c02,
        dm_draft=draft,
        pricing_rows=pricing,
        fx_snapshot={**FX_SNAPSHOT, "rate_krw": 1550.0},
        settings=db["settings"],
        dm_logs=db["dm_logs"],
        data_dir=tmp_data,
        elapsed_seconds=12.4,
        reference_date=REF_DATE,
        save_pdf=True,
    )
    assert res["ok"] is True
    assert res["log_entry"]["status"] == "발송완료"
    assert res["log_entry"]["p03_applied_price_krw"] == 223200
    assert Path(res["log_entry"]["pdf_path"]).exists()

    # Blocked customer send_dm must refuse and log 발송차단
    c07 = db["customer_map"]["C07"]
    d07 = build_dm_draft(c07, pricing, FX_SNAPSHOT, db["templates"], db["settings"])
    res_blk = send_dm(
        customer=c07,
        dm_draft=d07,
        pricing_rows=pricing,
        fx_snapshot=FX_SNAPSHOT,
        settings=db["settings"],
        dm_logs=res["dm_logs"],
        data_dir=tmp_data,
        reference_date=REF_DATE,
        save_pdf=False,
    )
    assert res_blk["ok"] is False
    assert res_blk["log_entry"]["status"] == "발송차단"


def test_run_kpi2_audit_zero_error_rate() -> None:
    db = load_all_data(DEFAULT_DATA_DIR)
    pricing = calculate_product_pricing(db["products"], 1470.0)
    audit = run_kpi2_audit(
        db["customers"], pricing, FX_SNAPSHOT, db["templates"], db["settings"], reference_date=REF_DATE
    )
    assert audit["total_cases"] == 12
    assert audit["eligible_correctly"] == 6
    assert audit["blocked_correctly"] == 6
    assert audit["mismatches"] == 0
    assert audit["error_rate_pct"] == 0.0
