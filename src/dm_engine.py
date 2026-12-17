"""DM drafting, 5-point legal/format guardrail validation, hybrid sending, and KPI 2 audit."""

from __future__ import annotations

import re
import smtplib
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from src.db import DEFAULT_DATA_DIR, append_dm_log, get_today_sent_count
from src.llm_client import get_api_key
from src.pdf_generator import generate_proposal_pdf

KST = timezone(timedelta(hours=9))
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
UNRESOLVED_VAR_REGEX = re.compile(r"\{[^{}]+\}")

CONSENT_VALID_DAYS = 730
SALES_EXCEPTION_DAYS = 183


def _parse_iso_date(value: str) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def select_template(
    customer: dict[str, Any],
    templates: list[dict[str, Any]],
    template_id_override: str | None = None,
) -> dict[str, Any]:
    """Select template by explicit override or by (dm_type, industry) falling back to '전체'."""
    if template_id_override:
        for tpl in templates:
            if tpl.get("template_id") == template_id_override:
                return tpl

    dm_type = customer.get("dm_type", "표준 제안서 DM")
    industry = customer.get("industry", "")

    for tpl in templates:
        if tpl.get("dm_type") == dm_type and tpl.get("target_industry") == industry:
            return tpl
    for tpl in templates:
        if tpl.get("dm_type") == dm_type and tpl.get("target_industry") == "전체":
            return tpl
    if templates:
        return templates[0]
    raise ValueError("No DM templates available")


def format_price_table_text(
    pricing_rows: list[dict[str, Any]],
    fx_snapshot: dict[str, Any],
) -> str:
    """Format FX-adjusted product prices into clean multi-line text for DM insertion."""
    rate = float(fx_snapshot.get("rate_krw") or 1470.0)
    fixed_at = fx_snapshot.get("fixed_at_kst", "")
    lines = [f"[기준환율: 1 USD = {rate:,.2f}원 ({fixed_at})]"]
    for row in pricing_rows:
        fx_tag = " [USD 환율 연동]" if row["is_fx_linked"] else ""
        lines.append(
            f"- {row['name']} ({row['unit']}): {int(row['applied_price_krw']):,}원{fx_tag}"
        )
    return "\n".join(lines)


def build_dm_draft(
    customer: dict[str, Any],
    pricing_rows: list[dict[str, Any]],
    fx_snapshot: dict[str, Any],
    templates: list[dict[str, Any]],
    settings: dict[str, Any],
    custom_note_override: str | None = None,
    template_id_override: str | None = None,
) -> dict[str, Any]:
    """Render DM subject and body from template, customer context, and FX-adjusted pricing."""
    tpl = select_template(customer, templates, template_id_override=template_id_override)
    company_info = (
        f"{settings.get('company_name', '')} | {settings.get('contact_info', '')}"
    ).strip(" |")
    unsubscribe_notice = str(settings.get("unsubscribe_notice") or "").strip()

    custom_note = (
        custom_note_override
        if custom_note_override is not None
        else str(customer.get("custom_note") or "").strip()
    )
    if not custom_note and customer.get("needs_memo"):
        custom_note = f"참고 말씀 주신 '{customer['needs_memo']}' 건에 맞춰 최적 구성을 준비했습니다."
    if not custom_note:
        custom_note = "귀사의 업무 효율과 비용 최적화를 위한 맞춤형 구성을 안내드립니다."

    main_products = str(customer.get("main_products") or "").strip() or "주요 제품·서비스"
    price_table_text = format_price_table_text(pricing_rows, fx_snapshot)

    replacements = {
        "{거래처명}": str(customer.get("name") or ""),
        "{업종}": str(customer.get("industry") or ""),
        "{주요 상품}": main_products,
        "{담당자명}": str(customer.get("rep_name") or "담당자"),
        "{맞춤 문구}": custom_note,
        "{단가표}": price_table_text,
        "{회사 소개}": str(settings.get("company_intro") or ""),
        "{첫 거래 혜택}": str(settings.get("first_order_benefit") or ""),
        "{회사 정보}": company_info,
        "{수신거부 안내}": unsubscribe_notice,
    }

    subject = str(tpl.get("subject") or "")
    body = str(tpl.get("body") or "")
    for token, val in replacements.items():
        subject = subject.replace(token, val)
        body = body.replace(token, val)

    subject = subject.strip()
    if subject and not subject.startswith("(광고)"):
        subject = f"(광고) {subject}"

    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    if unsubscribe_notice and "수신거부" not in body:
        body = f"{body}\n\n{unsubscribe_notice}".strip()

    return {
        "template_id": tpl.get("template_id", ""),
        "dm_type": tpl.get("dm_type", customer.get("dm_type", "")),
        "subject": subject,
        "body": body,
        "custom_note_used": custom_note,
    }


def validate_dm_eligibility(
    customer: dict[str, Any],
    subject: str,
    body: str,
    today_sent_count: int,
    settings: dict[str, Any],
    reference_date: date | None = None,
) -> dict[str, Any]:
    """Evaluate 5 legal, format, and operational guardrails before allowing DM dispatch."""
    ref_date = reference_date or datetime.now(KST).date()
    is_sales_customer = customer.get("customer_type") == "매출 고객"
    ad_consent = bool(customer.get("ad_consent"))
    consent_date = _parse_iso_date(str(customer.get("consent_date") or ""))
    last_sale_date = _parse_iso_date(str(customer.get("last_sale_date") or ""))

    recent_sales_exception = (
        is_sales_customer
        and last_sale_date is not None
        and 0 <= (ref_date - last_sale_date).days <= SALES_EXCEPTION_DAYS
    )
    consent_within_2y = (
        ad_consent
        and consent_date is not None
        and 0 <= (ref_date - consent_date).days <= CONSENT_VALID_DAYS
    )

    checks: list[dict[str, Any]] = []

    # 1. Legal basis check (Information & Communications Network Act Art. 50)
    if recent_sales_exception:
        legal_ok = True
        days_since_sale = (ref_date - last_sale_date).days if last_sale_date else 0
        legal_detail = f"매출 고객 6개월 거래 예외 적용 (최근 거래 {days_since_sale}일 전)"
    elif ad_consent:
        legal_ok = True
        legal_detail = "광고 수신 동의 확인됨"
    elif is_sales_customer:
        legal_ok = False
        legal_detail = "최근 거래일 6개월 초과 및 광고 수신 미동의"
    else:
        legal_ok = False
        legal_detail = "비매출 고객 광고 수신 미동의"
    checks.append({"key": "legal_basis", "label": "법적 발송 자격", "passed": legal_ok, "detail": legal_detail})

    # 2. Consent validity period (2 years)
    if recent_sales_exception and not ad_consent:
        expiry_ok = True
        expiry_detail = "6개월 이내 기존 거래 예외로 동의 만료 해당 없음"
    elif consent_within_2y:
        days_since_consent = (ref_date - consent_date).days if consent_date else 0
        expiry_ok = True
        expiry_detail = f"동의일 유효 ({customer.get('consent_date')}, {days_since_consent}일 경과)"
    elif ad_consent and consent_date is None:
        expiry_ok = False
        expiry_detail = "광고 수신 동의일이 누락되었거나 형식이 올바르지 않음"
    elif ad_consent and consent_date is not None:
        expiry_ok = False
        expiry_detail = f"광고 수신 동의일 2년 경과 ({customer.get('consent_date')})"
    else:
        expiry_ok = False
        expiry_detail = "유효한 수신 동의 기록 없음"
    checks.append({"key": "consent_expiry", "label": "동의 유효기간(2년)", "passed": expiry_ok, "detail": expiry_detail})

    # 3. Email format
    email = str(customer.get("email") or "").strip()
    email_ok = bool(EMAIL_REGEX.match(email))
    email_detail = f"유효한 이메일 ({email})" if email_ok else f"이메일 형식 오류 ({email or '비어 있음'})"
    checks.append({"key": "email_format", "label": "이메일 형식", "passed": email_ok, "detail": email_detail})

    # 4. Content & mandatory legal markers
    unresolved_tokens = UNRESOLVED_VAR_REGEX.findall(f"{subject}\n{body}")
    has_ad_prefix = str(subject or "").strip().startswith("(광고)")
    has_unsubscribe = "수신거부" in str(body or "")
    has_body = bool(str(body or "").strip())
    if not has_body:
        content_ok = False
        content_detail = "DM 본문이 비어 있음"
    elif unresolved_tokens:
        content_ok = False
        content_detail = f"미치환 템플릿 변수 잔존: {', '.join(unresolved_tokens)}"
    elif not has_ad_prefix:
        content_ok = False
        content_detail = "제목 앞에 '(광고)' 표기 누락"
    elif not has_unsubscribe:
        content_ok = False
        content_detail = "본문에 '수신거부' 안내 누락"
    else:
        content_ok = True
        content_detail = "본문·변수 치환·(광고)·수신거부 표기 정상"
    checks.append({"key": "template_and_legal_text", "label": "문구·필수표기 검증", "passed": content_ok, "detail": content_detail})

    # 5. Daily send limit
    daily_limit = int(settings.get("daily_dm_limit") or 90)
    limit_ok = today_sent_count < daily_limit
    limit_detail = (
        f"일일 한도 내 ({today_sent_count}/{daily_limit}건)"
        if limit_ok
        else f"일일 발송 한도 초과 ({today_sent_count}/{daily_limit}건)"
    )
    checks.append({"key": "daily_limit", "label": "일일 발송 한도", "passed": limit_ok, "detail": limit_detail})

    blocking_reasons = [f"{c['label']}: {c['detail']}" for c in checks if not c["passed"]]
    return {
        "eligible": len(blocking_reasons) == 0,
        "checks": checks,
        "blocking_reasons": blocking_reasons,
    }


def is_smtp_configured() -> bool:
    """Return True when SMTP_HOST, SMTP_USER, and SMTP_PASS are configured."""
    return bool(get_api_key("SMTP_HOST") and get_api_key("SMTP_USER") and get_api_key("SMTP_PASS"))


def _send_via_smtp_if_configured(
    recipient: str,
    reply_to: str,
    subject: str,
    body: str,
    pdf_bytes: bytes,
    pdf_filename: str,
) -> tuple[bool, str]:
    """Send real email with PDF attachment if SMTP env/secrets are set; else report simulation."""
    host = get_api_key("SMTP_HOST")
    user = get_api_key("SMTP_USER")
    password = get_api_key("SMTP_PASS")
    if not (host and user and password):
        return False, "시뮬레이션 발송 (SMTP 미설정 · 로컬 로그 및 PDF 저장)"

    port = int(get_api_key("SMTP_PORT") or 587)
    sender = get_api_key("SMTP_FROM") or user

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(body)
    msg.add_attachment(
        pdf_bytes,
        maintype="application",
        subtype="pdf",
        filename=pdf_filename,
    )

    with smtplib.SMTP(host, port, timeout=15) as server:
        server.starttls()
        server.login(user, password)
        server.send_message(msg)
    return True, f"SMTP 실제 발송 완료 ({host})"


def send_dm(
    customer: dict[str, Any],
    dm_draft: dict[str, Any],
    pricing_rows: list[dict[str, Any]],
    fx_snapshot: dict[str, Any],
    settings: dict[str, Any],
    dm_logs: list[dict[str, Any]],
    data_dir: Path | str = DEFAULT_DATA_DIR,
    elapsed_seconds: float | None = None,
    reference_date: date | None = None,
    test_mode_override: bool | None = None,
    test_recipient_override: str | None = None,
    save_pdf: bool = True,
) -> dict[str, Any]:
    """Re-validate 5 guardrails, generate PDF, dispatch DM (or block), and persist dm_logs.json."""
    now_kst = datetime.now(KST)
    ref_date = reference_date or now_kst.date()
    today_count = get_today_sent_count(dm_logs, reference_date=ref_date)

    validation = validate_dm_eligibility(
        customer=customer,
        subject=dm_draft.get("subject", ""),
        body=dm_draft.get("body", ""),
        today_sent_count=today_count,
        settings=settings,
        reference_date=ref_date,
    )

    test_mode = bool(settings.get("test_mode", True)) if test_mode_override is None else test_mode_override
    fallback_test_email = str(test_recipient_override or "").strip() or str(
        settings.get("test_recipient") or customer.get("email") or ""
    )
    target_email = fallback_test_email if test_mode else str(customer.get("email") or "")
    p03_row = next((r for r in pricing_rows if r["product_id"] == "P03"), None)
    p03_price = int(p03_row["applied_price_krw"]) if p03_row else 0

    ts_label = now_kst.strftime("%Y-%m-%d %H:%M:%S")
    if not validation["eligible"]:
        entry = {
            "timestamp_kst": ts_label,
            "customer_id": customer["customer_id"],
            "customer_name": customer["name"],
            "dm_type": dm_draft.get("dm_type", ""),
            "template_id": dm_draft.get("template_id", ""),
            "recipient": target_email,
            "test_mode": test_mode,
            "fx_rate_krw": float(fx_snapshot.get("rate_krw") or 1470.0),
            "p03_applied_price_krw": p03_price,
            "status": "발송차단",
            "delivery_channel": "발송 제한 (사전 점검 미충족)",
            "blocking_reasons": validation["blocking_reasons"],
            "elapsed_seconds": round(float(elapsed_seconds or 0.0), 3),
            "pdf_path": "",
        }
        updated_logs = append_dm_log(entry, data_dir=data_dir)
        return {"ok": False, "validation": validation, "log_entry": entry, "dm_logs": updated_logs}

    pdf_filename = f"proposal_{customer['customer_id']}_{now_kst.strftime('%Y%m%d_%H%M%S')}.pdf"
    pdf_out_path = (Path(data_dir).parent / "outputs" / pdf_filename) if save_pdf else None
    try:
        pdf_bytes = generate_proposal_pdf(
            customer=customer,
            dm_draft=dm_draft,
            pricing_rows=pricing_rows,
            fx_snapshot=fx_snapshot,
            settings=settings,
            output_path=pdf_out_path,
        )
    except OSError:
        pdf_out_path = None
        pdf_bytes = generate_proposal_pdf(
            customer=customer,
            dm_draft=dm_draft,
            pricing_rows=pricing_rows,
            fx_snapshot=fx_snapshot,
            settings=settings,
            output_path=None,
        )

    try:
        sent_real, channel_note = _send_via_smtp_if_configured(
            recipient=target_email,
            reply_to=str(customer.get("rep_email") or ""),
            subject=dm_draft["subject"],
            body=dm_draft["body"],
            pdf_bytes=pdf_bytes,
            pdf_filename=pdf_filename,
        )
    except Exception as exc:
        sent_real = False
        channel_note = f"SMTP 실패로 시뮬레이션 폴백 ({exc})"

    entry = {
        "timestamp_kst": ts_label,
        "customer_id": customer["customer_id"],
        "customer_name": customer["name"],
        "dm_type": dm_draft.get("dm_type", ""),
        "template_id": dm_draft.get("template_id", ""),
        "recipient": target_email,
        "test_mode": test_mode,
        "fx_rate_krw": float(fx_snapshot.get("rate_krw") or 1470.0),
        "p03_applied_price_krw": p03_price,
        "status": "발송완료",
        "delivery_channel": channel_note,
        "sent_real_email": sent_real,
        "blocking_reasons": [],
        "elapsed_seconds": round(float(elapsed_seconds or 0.0), 3),
        "pdf_filename": pdf_filename,
        "pdf_path": str(pdf_out_path) if pdf_out_path else "",
    }
    updated_logs = append_dm_log(entry, data_dir=data_dir)
    return {
        "ok": True,
        "validation": validation,
        "log_entry": entry,
        "pdf_bytes": pdf_bytes,
        "pdf_filename": pdf_filename,
        "mail_subject": dm_draft["subject"],
        "mail_body": dm_draft["body"],
        "dm_logs": updated_logs,
    }


def run_kpi2_audit(
    customers: list[dict[str, Any]],
    pricing_rows: list[dict[str, Any]],
    fx_snapshot: dict[str, Any],
    templates: list[dict[str, Any]],
    settings: dict[str, Any],
    reference_date: date | None = None,
) -> dict[str, Any]:
    """Run automated 5-point guardrail verification across all DB customers + synthetic fault injections."""
    ref_date = reference_date or datetime.now(KST).date()
    cases: list[dict[str, Any]] = []
    expected_eligible_ids = {"C01", "C02", "C03", "C04", "C05", "C06"}

    for cust in customers:
        draft = build_dm_draft(cust, pricing_rows, fx_snapshot, templates, settings)
        val = validate_dm_eligibility(
            customer=cust,
            subject=draft["subject"],
            body=draft["body"],
            today_sent_count=0,
            settings=settings,
            reference_date=ref_date,
        )
        expected_pass = cust["customer_id"] in expected_eligible_ids
        actual_pass = val["eligible"]
        cases.append(
            {
                "case_id": cust["customer_id"],
                "customer_name": cust["name"],
                "expected": "발송 가능" if expected_pass else "차단",
                "actual": "발송 가능" if actual_pass else "차단",
                "matched": expected_pass == actual_pass,
                "reason": "정상 통과" if actual_pass else "; ".join(val["blocking_reasons"]),
            }
        )

    # Synthetic Fault Injection 1: Unresolved template placeholder
    c01 = next((c for c in customers if c["customer_id"] == "C01"), customers[0])
    bad_val_token = validate_dm_eligibility(
        customer=c01,
        subject="(광고) 테스트",
        body="안녕하세요 {거래처명}님. 수신거부 안내입니다.",
        today_sent_count=0,
        settings=settings,
        reference_date=ref_date,
    )
    cases.append(
        {
            "case_id": "FAULT-01",
            "customer_name": "결함주입: 미치환 변수 {거래처명}",
            "expected": "차단",
            "actual": "발송 가능" if bad_val_token["eligible"] else "차단",
            "matched": not bad_val_token["eligible"],
            "reason": "; ".join(bad_val_token["blocking_reasons"]),
        }
    )

    # Synthetic Fault Injection 2: Daily limit exceeded (90/90)
    daily_limit = int(settings.get("daily_dm_limit") or 90)
    draft_c01 = build_dm_draft(c01, pricing_rows, fx_snapshot, templates, settings)
    bad_val_limit = validate_dm_eligibility(
        customer=c01,
        subject=draft_c01["subject"],
        body=draft_c01["body"],
        today_sent_count=daily_limit,
        settings=settings,
        reference_date=ref_date,
    )
    cases.append(
        {
            "case_id": "FAULT-02",
            "customer_name": f"결함주입: 일일 한도 초과 ({daily_limit}/{daily_limit})",
            "expected": "차단",
            "actual": "발송 가능" if bad_val_limit["eligible"] else "차단",
            "matched": not bad_val_limit["eligible"],
            "reason": "; ".join(bad_val_limit["blocking_reasons"]),
        }
    )

    total_cases = len(cases)
    mismatches = sum(1 for item in cases if not item["matched"])
    blocked_count = sum(1 for item in cases if item["actual"] == "차단")
    eligible_count = sum(1 for item in cases if item["actual"] == "발송 가능")
    error_rate_pct = round((mismatches / total_cases) * 100.0, 2) if total_cases else 0.0

    return {
        "total_cases": total_cases,
        "eligible_correctly": eligible_count,
        "blocked_correctly": blocked_count,
        "mismatches": mismatches,
        "error_rate_pct": error_rate_pct,
        "cases": cases,
    }
