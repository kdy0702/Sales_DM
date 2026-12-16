"""ReportLab Korean PDF proposal and FX-locked price-sheet generator."""

from __future__ import annotations

import io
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
    """Escape XML entities and preserve line breaks for ReportLab Paragraph."""
    safe = escape(str(text or "")).replace("\n", "<br/>")
    return Paragraph(safe, style)


def generate_proposal_pdf(
    customer: dict[str, Any],
    dm_draft: dict[str, Any],
    pricing_rows: list[dict[str, Any]],
    fx_snapshot: dict[str, Any],
    settings: dict[str, Any],
    output_path: Path | str | None = None,
) -> bytes:
    """Render an executive 1-page A4 proposal PDF with FX-adjusted pricing and DM text."""
    font_reg, font_bold = _register_korean_fonts()
    base_styles = getSampleStyleSheet()

    style_title = ParagraphStyle(
        "SalesDMTitle",
        parent=base_styles["Normal"],
        fontName=font_bold,
        fontSize=15,
        leading=20,
        textColor=colors.white,
    )
    style_subtitle = ParagraphStyle(
        "SalesDMSubtitle",
        parent=base_styles["Normal"],
        fontName=font_reg,
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#DBEAFE"),
    )
    style_section = ParagraphStyle(
        "SalesDMSection",
        parent=base_styles["Normal"],
        fontName=font_bold,
        fontSize=10.5,
        leading=14,
        textColor=colors.HexColor("#1E3A8A"),
        spaceBefore=6,
        spaceAfter=4,
    )
    style_body = ParagraphStyle(
        "SalesDMBody",
        parent=base_styles["Normal"],
        fontName=font_reg,
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#0F172A"),
    )
    style_small = ParagraphStyle(
        "SalesDMSmall",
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
        title=f"{customer.get('name', '고객')} 맞춤 제안서",
    )

    story: list[Any] = []
    company_name = settings.get("company_name", "Sales DM Copilot")

    header_table = Table(
        [
            [_p(f"{company_name} · B2B 맞춤 견적 및 제안서", style_title)],
            [
                _p(
                    f"유형: {dm_draft.get('dm_type', '')} ({dm_draft.get('template_id', '')})  |  "
                    f"적용 환율: 1 USD = {float(fx_snapshot.get('rate_krw', 1470)):,.2f}원 "
                    f"({fx_snapshot.get('fixed_at_kst', '')})",
                    style_subtitle,
                )
            ],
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
    story.append(Spacer(1, 6))

    contact_full = f"{customer.get('contact_name', '')} {customer.get('contact_title', '')}".strip() or "-"
    info_data = [
        [
            _p("<b>수신 거래처</b>", style_body),
            _p(f"{customer.get('name', '')} ({customer.get('customer_id', '')})", style_body),
            _p("<b>업종 / 구분</b>", style_body),
            _p(f"{customer.get('industry', '')} / {customer.get('customer_type', '')}", style_body),
        ],
        [
            _p("<b>고객 담당자</b>", style_body),
            _p(f"{contact_full} ({customer.get('email', '')})", style_body),
            _p("<b>영업 담당자</b>", style_body),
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
    story.append(Spacer(1, 6))

    story.append(_p("1. 기준환율 반영 상품 단가표", style_section))
    fx_banner = Paragraph(
        escape(
            f"환율 기준: {fx_snapshot.get('basis_note', '')} | "
            f"1 USD = {float(fx_snapshot.get('rate_krw', 1470)):,.2f}원 | "
            f"출처: {fx_snapshot.get('source', '')}"
        ),
        style_small,
    )
    story.append(fx_banner)
    story.append(Spacer(1, 4))

    price_rows_table: list[list[Any]] = [
        [
            _p("<b>코드</b>", style_small),
            _p("<b>상품·서비스명</b>", style_small),
            _p("<b>단위</b>", style_small),
            _p("<b>기준 구분</b>", style_small),
            _p("<b>적용 단가(원)</b>", style_small),
            _p("<b>예상 이익률</b>", style_small),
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
                _p(row["name"], style_small),
                _p(row["unit"], style_small),
                _p(basis_txt, style_small),
                _p(f"{int(row['applied_price_krw']):,}원", style_small),
                _p(f"{row['margin_pct']:.1f}%", style_small),
            ]
        )

    price_table = Table(
        price_rows_table,
        colWidths=[16 * mm, 52 * mm, 16 * mm, 38 * mm, 34 * mm, 24 * mm],
    )
    table_styles = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EFF6FF")),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ("ALIGN", (4, 1), (5, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]
    for r_idx in fx_highlight_indices:
        table_styles.append(("BACKGROUND", (0, r_idx), (-1, r_idx), colors.HexColor("#FEFCE8")))
    price_table.setStyle(TableStyle(table_styles))
    story.append(price_table)
    story.append(Spacer(1, 8))

    story.append(_p("2. 고객 맞춤 안내 메시지 (DM 본문)", style_section))
    story.append(_p(f"<b>제목:</b> {dm_draft.get('subject', '')}", style_body))
    story.append(Spacer(1, 4))

    body_box = Table([[_p(dm_draft.get("body", ""), style_body)]], colWidths=[180 * mm])
    body_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(body_box)
    story.append(Spacer(1, 8))

    footer_text = f"{company_name} | {settings.get('contact_info', '')}"
    story.append(_p(footer_text, style_small))

    doc.build(story)
    pdf_bytes = buffer.getvalue()
    buffer.close()

    if output_path is not None:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(pdf_bytes)

    return pdf_bytes
