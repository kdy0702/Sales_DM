"""ReportLab Korean PDF official B2B quotation & proposal generator (distinct from DM copy)."""

from __future__ import annotations

import io
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

KST = timezone(timedelta(hours=9))
_FONT_CACHE: tuple[str, str] | None = None


def _register_korean_fonts() -> tuple[str, str]:
    """Register Korean TTF font pair once with safe cross-platform fallbacks."""
    global _FONT_CACHE
    if _FONT_CACHE is not None:
        return _FONT_CACHE

    candidates = [
        (
            "MalgunGothic",
            Path(r"C:\Windows\Fonts\malgun.ttf"),
            "MalgunGothicBold",
            Path(r"C:\Windows\Fonts\malgunbd.ttf"),
        ),
        (
            "NanumGothic",
            Path("/usr/share/fonts/truetype/nanum/NanumGothic.ttf"),
            "NanumGothicBold",
            Path("/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf"),
        ),
        (
            "UnDotum",
            Path("/usr/share/fonts/truetype/unfonts-core/UnDotum.ttf"),
            "UnDotumBold",
            Path("/usr/share/fonts/truetype/unfonts-core/UnDotumBold.ttf"),
        ),
    ]

    for reg_name, reg_path, bold_name, bold_path in candidates:
        if reg_path.exists():
            try:
                if reg_name not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(TTFont(reg_name, str(reg_path)))
                resolved_bold = reg_name
                if bold_path.exists():
                    if bold_name not in pdfmetrics.getRegisteredFontNames():
                        pdfmetrics.registerFont(TTFont(bold_name, str(bold_path)))
                    resolved_bold = bold_name
                _FONT_CACHE = (reg_name, resolved_bold)
                return _FONT_CACHE
            except Exception:
                continue

    _FONT_CACHE = ("Helvetica", "Helvetica-Bold")
    return _FONT_CACHE


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    """Render plain text safely inside ReportLab Paragraph without raw HTML tag leaks."""
    safe = escape(str(text or "")).replace("\n", "<br/>")
    return Paragraph(safe, style)


def _build_proposal_sections(
    customer: dict[str, Any],
    dm_draft: dict[str, Any],
    fx_snapshot: dict[str, Any],
    settings: dict[str, Any],
    issue_date: date | None = None,
) -> dict[str, Any]:
    """Assemble clean customer-facing proposal copy separated from DM marketing headers/footers."""
    today = issue_date or datetime.now(KST).date()
    valid_until = today + timedelta(days=7)
    doc_no = f"QT-{today.strftime('%Y%m%d')}-{customer.get('customer_id', 'C00')}"

    company_name = str(settings.get("company_name") or "Sales DM Copilot")
    company_intro = str(settings.get("company_intro") or "")
    industry = str(customer.get("industry") or "기업")
    main_products = str(customer.get("main_products") or "").strip()
    needs_memo = str(customer.get("needs_memo") or "").strip()
    custom_note = str(dm_draft.get("custom_note_used") or customer.get("custom_note") or "").strip()
    rate_krw = float(fx_snapshot.get("rate_krw") or 1470.0)

    summary_lines: list[str] = []
    if company_intro:
        summary_lines.append(company_intro)

    if customer.get("customer_type") == "매출 고객":
        focus_txt = f"'{main_products}'" if main_products else "당사 주요 제품·서비스"
        summary_lines.append(
            f"기존 거래 이력 및 {industry} 현장 운영 환경을 고려하여 {focus_txt} 중심의 공식 공급 제안서를 제출합니다."
        )
    else:
        summary_lines.append(
            f"{industry} 분야 고객사의 도입 검토에 맞춰 표준 공급 단가 및 초기 도입 지원 조건을 정리하여 제안드립니다."
        )

    if needs_memo:
        summary_lines.append(f"• 고객 요청·검토 사항: {needs_memo}")
    if custom_note:
        summary_lines.append(f"• 맞춤형 제안 포인트: {custom_note}")

    benefit_banner = ""
    if customer.get("customer_type") != "매출 고객" and settings.get("first_order_benefit"):
        benefit_banner = f"첫 거래 도입 혜택: {settings['first_order_benefit']}"

    fx_footnote = (
        f"적용 환율: 1 USD = {rate_krw:,.2f}원 ({fx_snapshot.get('fixed_at_kst', '')} · "
        f"{fx_snapshot.get('source', '')}) | 본 단가는 VAT 별도이며, 기준환율 고시일 기준 유효기간 내 적용됩니다."
    )

    rep_name = str(customer.get("rep_name") or "영업담당자")
    rep_email = str(customer.get("rep_email") or "")
    contact_info = str(settings.get("contact_info") or "")
    terms_lines = [
        f"1. 견적 유효기간: 발행일({today.isoformat()})로부터 7일간 ({valid_until.isoformat()}까지)",
        "2. 납품 및 설치·교육 일정: 발주 확정 후 고객사 일정에 맞춰 담당 매니저가 별도 조율합니다.",
        f"3. 담당 및 문의: {rep_name} ({rep_email}) | 대표 연락처 {contact_info}".strip(),
    ]

    return {
        "doc_no": doc_no,
        "issue_date": today.isoformat(),
        "valid_until": valid_until.isoformat(),
        "header_title": f"{company_name} · B2B 공식 견적 및 맞춤 제안서",
        "header_meta": (
            f"문서번호: {doc_no}  |  발행일: {today.isoformat()}  |  "
            f"유효기간: {valid_until.isoformat()}까지  |  적용환율: 1 USD = {rate_krw:,.2f}원"
        ),
        "summary_text": "\n".join(summary_lines),
        "benefit_banner": benefit_banner,
        "fx_footnote": fx_footnote,
        "terms_text": "\n".join(terms_lines),
        "footer_text": f"{company_name} | {contact_info}",
    }


def generate_proposal_pdf(
    customer: dict[str, Any],
    dm_draft: dict[str, Any],
    pricing_rows: list[dict[str, Any]],
    fx_snapshot: dict[str, Any],
    settings: dict[str, Any],
    output_path: Path | str | None = None,
) -> bytes:
    """Render an executive 1-page A4 official quotation & proposal PDF (free of DM tags or internal margins)."""
    font_reg, font_bold = _register_korean_fonts()
    base_styles = getSampleStyleSheet()
    sections = _build_proposal_sections(customer, dm_draft, fx_snapshot, settings)

    style_title = ParagraphStyle(
        "SalesPropTitle",
        parent=base_styles["Normal"],
        fontName=font_bold,
        fontSize=14.5,
        leading=20,
        textColor=colors.white,
    )
    style_subtitle = ParagraphStyle(
        "SalesPropSubtitle",
        parent=base_styles["Normal"],
        fontName=font_reg,
        fontSize=8.2,
        leading=12,
        textColor=colors.HexColor("#DBEAFE"),
    )
    style_section = ParagraphStyle(
        "SalesPropSection",
        parent=base_styles["Normal"],
        fontName=font_bold,
        fontSize=10.5,
        leading=14,
        textColor=colors.HexColor("#1E3A8A"),
        spaceBefore=6,
        spaceAfter=4,
    )
    style_label_bold = ParagraphStyle(
        "SalesPropLabelBold",
        parent=base_styles["Normal"],
        fontName=font_bold,
        fontSize=8.8,
        leading=12,
        textColor=colors.HexColor("#0F172A"),
    )
    style_th_bold = ParagraphStyle(
        "SalesPropThBold",
        parent=base_styles["Normal"],
        fontName=font_bold,
        fontSize=8.2,
        leading=11,
        textColor=colors.HexColor("#1E3A8A"),
    )
    style_body = ParagraphStyle(
        "SalesPropBody",
        parent=base_styles["Normal"],
        fontName=font_reg,
        fontSize=8.8,
        leading=13,
        textColor=colors.HexColor("#0F172A"),
    )
    style_benefit_bold = ParagraphStyle(
        "SalesPropBenefitBold",
        parent=base_styles["Normal"],
        fontName=font_bold,
        fontSize=8.8,
        leading=12,
        textColor=colors.HexColor("#1D4ED8"),
    )
    style_small = ParagraphStyle(
        "SalesPropSmall",
        parent=base_styles["Normal"],
        fontName=font_reg,
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#475569"),
    )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"{customer.get('name', '고객')} 공식 견적 및 맞춤 제안서",
    )

    story: list[Any] = []

    header_table = Table(
        [
            [_p(sections["header_title"], style_title)],
            [_p(sections["header_meta"], style_subtitle)],
        ],
        colWidths=[180 * mm],
    )
    header_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#1E3A8A")),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (0, 0), 10),
                ("BOTTOMPADDING", (0, 1), (0, 1), 10),
            ]
        )
    )
    story.append(header_table)
    story.append(Spacer(1, 7))

    contact_full = f"{customer.get('contact_name', '')} {customer.get('contact_title', '')}".strip() or "-"
    info_data = [
        [
            _p("수신 거래처", style_label_bold),
            _p(f"{customer.get('name', '')} ({customer.get('customer_id', '')})", style_body),
            _p("업종 / 구분", style_label_bold),
            _p(f"{customer.get('industry', '')} / {customer.get('customer_type', '')}", style_body),
        ],
        [
            _p("고객 담당자", style_label_bold),
            _p(f"{contact_full} ({customer.get('email', '')})", style_body),
            _p("영업 담당자", style_label_bold),
            _p(f"{customer.get('rep_name', '')} ({customer.get('rep_email', '')})", style_body),
        ],
    ]
    info_table = Table(info_data, colWidths=[28 * mm, 62 * mm, 28 * mm, 62 * mm])
    info_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
                ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#F1F5F9")),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(info_table)
    story.append(Spacer(1, 7))

    story.append(_p("1. 고객 맞춤형 제안 개요", style_section))
    overview_box = Table([[_p(sections["summary_text"], style_body)]], colWidths=[180 * mm])
    overview_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.append(overview_box)

    if sections["benefit_banner"]:
        story.append(Spacer(1, 4))
        benefit_box = Table([[_p(sections["benefit_banner"], style_benefit_bold)]], colWidths=[180 * mm])
        benefit_box.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#EFF6FF")),
                    ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#93C5FD")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 10),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(benefit_box)

    story.append(Spacer(1, 7))
    story.append(_p("2. 기준환율 반영 공식 공급 단가표 (VAT 별도)", style_section))
    story.append(_p(sections["fx_footnote"], style_small))
    story.append(Spacer(1, 4))

    price_rows_table: list[list[Any]] = [
        [
            _p("코드", style_th_bold),
            _p("상품·서비스명", style_th_bold),
            _p("분류", style_th_bold),
            _p("단위", style_th_bold),
            _p("가격 기준", style_th_bold),
            _p("공급 단가(원)", style_th_bold),
        ]
    ]
    fx_highlight_indices: list[int] = []
    for idx, row in enumerate(pricing_rows, start=1):
        basis_txt = f"USD ${row['cost_usd']:.0f} 환율연동" if row["is_fx_linked"] else "원화 고정가"
        if row["is_fx_linked"]:
            fx_highlight_indices.append(idx)
        price_rows_table.append(
            [
                _p(row["product_id"], style_small),
                _p(row["name"], style_body),
                _p(row.get("category", ""), style_small),
                _p(row["unit"], style_small),
                _p(basis_txt, style_small),
                _p(f"{int(row['applied_price_krw']):,}원", style_label_bold),
            ]
        )

    price_table = Table(
        price_rows_table,
        colWidths=[16 * mm, 54 * mm, 22 * mm, 16 * mm, 38 * mm, 34 * mm],
    )
    table_styles = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EFF6FF")),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ("ALIGN", (5, 1), (5, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]
    for r_idx in fx_highlight_indices:
        table_styles.append(("BACKGROUND", (0, r_idx), (-1, r_idx), colors.HexColor("#FEFCE8")))
    price_table.setStyle(TableStyle(table_styles))
    story.append(price_table)
    story.append(Spacer(1, 7))

    story.append(_p("3. 진행 절차 및 거래 조건", style_section))
    terms_box = Table([[_p(sections["terms_text"], style_body)]], colWidths=[180 * mm])
    terms_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.append(terms_box)
    story.append(Spacer(1, 8))
    story.append(_p(sections["footer_text"], style_small))

    doc.build(story)
    pdf_bytes = buffer.getvalue()
    buffer.close()

    if output_path is not None:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(pdf_bytes)

    return pdf_bytes
