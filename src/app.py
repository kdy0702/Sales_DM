"""Sales DM Copilot: FX-Locked One-Click DM Dashboard & Sales DB AI Assistant."""

from __future__ import annotations

import html
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

# Ensure project root is on sys.path whether launched via `streamlit run src/app.py` or `-m streamlit`.
_ROOT_DIR = Path(__file__).resolve().parent.parent
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

import pandas as pd
import streamlit as st

from src.chatbot import SALES_DM_QUICK_QUESTIONS, answer_sales_dm_question
from src.db import DEFAULT_DATA_DIR, get_today_sent_count, load_all_data
from src.dm_ai import DM_TONE_OPTIONS, refine_custom_message
from src.dm_engine import (
    build_dm_draft,
    is_smtp_configured,
    select_template,
    send_dm,
    validate_dm_eligibility,
)
from src.fx_engine import (
    calculate_product_pricing,
    compute_fx_trend_context,
    get_daily_fx_rate,
)
from src.llm_client import get_api_key, is_nvidia_configured
from src.pdf_generator import generate_proposal_pdf

KST = timezone(timedelta(hours=9))

st.set_page_config(
    page_title="Sales DM Copilot",
    page_icon="📨",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    html, body, [data-testid="stAppViewContainer"] {
        overflow-x: hidden;
    }
    .block-container {
        max-width: 100% !important;
        padding-top: 3.6rem !important;
        padding-left: 1.8rem !important;
        padding-right: 1.8rem !important;
        padding-bottom: 4.5rem !important;
    }
    [data-testid="stPopoverBody"] hr {
        margin: 0.45rem 0 !important;
    }
    .app-title {
        font-size: 1.75rem;
        font-weight: 800;
        color: #0F172A;
        letter-spacing: -0.02em;
        margin: 0;
        line-height: 1.2;
    }
    .fx-trend-card {
        background: #F8FAFC;
        border: 1px solid #BFDBFE;
        border-radius: 12px;
        padding: 0.7rem 0.95rem;
        margin-top: 0.45rem;
        margin-bottom: 0.75rem;
        word-break: keep-all;
    }
    .fx-trend-sim {
        background: #FEFCE8;
        border-color: #FDE047;
    }
    .fx-trend-grid {
        display: grid;
        grid-template-columns: 1fr 1fr 1.35fr;
        gap: 0.65rem;
        align-items: stretch;
    }
    .fx-stat-cell {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 9px;
        padding: 0.5rem 0.75rem;
        min-width: 0;
    }
    .fx-stat-today {
        background: #EFF6FF;
        border-color: #93C5FD;
    }
    .fx-stat-label {
        font-size: 0.74rem;
        color: #64748B;
        font-weight: 600;
        margin-bottom: 0.15rem;
    }
    .fx-stat-today .fx-stat-label {
        color: #1E40AF;
    }
    .fx-stat-val-row {
        display: flex;
        flex-direction: column;
        align-items: flex-start;
        gap: 0.28rem;
    }
    .fx-stat-val {
        font-size: 1.12rem;
        font-weight: 800;
        color: #0F172A;
        line-height: 1.25;
    }
    .fx-stat-today .fx-stat-val {
        color: #1E3A8A;
        font-size: 1.22rem;
    }
    .fx-delta-pill {
        display: inline-flex;
        align-items: center;
        font-size: 0.73rem;
        font-weight: 700;
        padding: 0.08rem 0.42rem;
        border-radius: 999px;
        white-space: nowrap;
    }
    .fx-delta-down {
        background: #ECFDF5;
        color: #047857;
        border: 1px solid #A7F3D0;
    }
    .fx-delta-up {
        background: #FEF2F2;
        color: #B91C1C;
        border: 1px solid #FECACA;
    }
    .fx-delta-flat {
        background: #F1F5F9;
        color: #475569;
        border: 1px solid #CBD5E1;
    }
    .fx-stat-meta {
        font-size: 0.72rem;
        color: #475569;
        margin-top: 0.18rem;
        line-height: 1.35;
    }
    .fx-source-nowrap {
        white-space: nowrap;
    }
    .fx-tip-row {
        margin-top: 0.55rem;
        padding: 0.45rem 0.75rem;
        background: #FFFFFF;
        border: 1px solid #DBEAFE;
        border-radius: 8px;
        font-size: 0.82rem;
        color: #1E293B;
        line-height: 1.45;
    }
    .kpi-grid {
        display: grid;
        grid-template-columns: 0.85fr 0.85fr 1.55fr;
        gap: 0.75rem;
        margin-bottom: 0.35rem;
    }
    .kpi-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 0.65rem 0.9rem;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
        min-width: 0;
    }
    .kpi-card-metric {
        display: flex;
        flex-direction: column;
        justify-content: center;
    }
    .kpi-label { font-size: 0.76rem; color: #64748B; margin-bottom: 0.15rem; }
    .kpi-val { font-size: 1.3rem; font-weight: 700; color: #0F172A; line-height: 1.25; overflow-wrap: anywhere; }
    .kpi-sub { font-size: 0.75rem; color: #1D4ED8; margin-top: 0.12rem; }
    .fx-prod-list {
        display: flex;
        flex-direction: column;
        gap: 0.28rem;
        margin-top: 0.22rem;
    }
    .fx-prod-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 0.5rem;
        font-size: 0.81rem;
        line-height: 1.35;
        padding: 0.16rem 0.4rem;
        border-radius: 6px;
        background: #F8FAFC;
        border: 1px solid #F1F5F9;
    }
    .fx-prod-name {
        color: #1E293B;
        font-weight: 500;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
    }
    .fx-prod-usd {
        font-size: 0.72rem;
        color: #64748B;
        font-weight: 500;
    }
    .fx-prod-price {
        color: #0F172A;
        font-weight: 700;
        white-space: nowrap;
    }
    .fx-prod-diff {
        font-size: 0.72rem;
        font-weight: 600;
        color: #475569;
    }
    .info-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 0.7rem 0.85rem;
        font-size: 0.83rem;
        color: #1E293B;
        line-height: 1.65;
        min-height: 205px;
        word-break: keep-all;
        overflow-wrap: anywhere;
    }
    .info-badge {
        display: inline-block;
        background: #EFF6FF;
        border: 1px solid #BFDBFE;
        color: #1E40AF;
        border-radius: 6px;
        padding: 0.04rem 0.4rem;
        font-size: 0.77rem;
        font-weight: 600;
    }
    .info-badge-slate {
        display: inline-block;
        background: #F1F5F9;
        border: 1px solid #CBD5E1;
        color: #334155;
        border-radius: 6px;
        padding: 0.04rem 0.4rem;
        font-size: 0.77rem;
        font-weight: 500;
    }
    .info-email-badge {
        font-size: 0.74rem;
        word-break: break-all;
    }
    .guard-pass {
        background: #F0FDF4; border: 1px solid #BBF7D0; color: #166534;
        padding: 0.28rem 0.55rem; border-radius: 6px; font-size: 0.80rem; margin-bottom: 0.28rem;
        line-height: 1.35; word-break: keep-all; overflow-wrap: anywhere;
    }
    .guard-fail {
        background: #FEF2F2; border: 1px solid #FECACA; color: #991B1B;
        padding: 0.28rem 0.55rem; border-radius: 6px; font-size: 0.80rem; margin-bottom: 0.28rem;
        line-height: 1.35; word-break: keep-all; overflow-wrap: anywhere;
    }
    .receipt-card {
        background: linear-gradient(135deg, #ECFDF5 0%, #F0FDF4 100%);
        border: 1.5px solid #34D399;
        border-radius: 10px;
        padding: 0.75rem 0.95rem;
        margin-top: 0.45rem;
        margin-bottom: 0.55rem;
        color: #064E3B;
        word-break: keep-all;
        overflow-wrap: anywhere;
    }
    .receipt-title {
        font-size: 0.93rem;
        font-weight: 700;
        margin-bottom: 0.3rem;
        color: #065F46;
    }
    .receipt-meta {
        font-size: 0.82rem;
        line-height: 1.5;
    }
    a.mailto-btn, a.mailto-btn:link, a.mailto-btn:visited {
        display: inline-block;
        margin-top: 0.45rem;
        background: #0F172A;
        color: #FFFFFF !important;
        text-decoration: none !important;
        padding: 0.4rem 0.85rem;
        border-radius: 7px;
        font-size: 0.81rem;
        font-weight: 600;
    }
    a.mailto-btn:hover { background: #1E293B; text-decoration: none !important; }
    .chat-hero {
        background: linear-gradient(135deg, #1E3A8A 0%, #1D4ED8 100%);
        border-radius: 12px;
        padding: 0.75rem 0.95rem;
        color: #FFFFFF;
        margin-bottom: 0.5rem;
        box-shadow: 0 2px 6px rgba(30, 58, 138, 0.16);
    }
    .chat-hero-title {
        font-size: 1.03rem;
        font-weight: 700;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
        margin-bottom: 0.15rem;
    }
    .chat-hero-sub {
        font-size: 0.75rem;
        color: #DBEAFE;
    }
    .chat-pill-row {
        display: flex;
        flex-wrap: wrap;
        gap: 0.35rem;
        margin-bottom: 0.5rem;
    }
    .chat-pill {
        background: #F1F5F9;
        border: 1px solid #CBD5E1;
        border-radius: 999px;
        padding: 0.18rem 0.58rem;
        font-size: 0.73rem;
        color: #334155;
        font-weight: 500;
    }
    .chat-pill-live {
        background: #ECFDF5;
        border-color: #A7F3D0;
        color: #065F46;
    }
    .chat-pill-offline {
        background: #EFF6FF;
        border-color: #BFDBFE;
        color: #1E40AF;
    }
    .chat-welcome-box {
        background: #F8FAFC;
        border: 1px dashed #CBD5E1;
        border-radius: 10px;
        padding: 0.8rem 0.9rem;
        font-size: 0.82rem;
        color: #475569;
        line-height: 1.55;
        word-break: keep-all;
    }
    .chat-cite {
        margin-top: 0.35rem;
        padding: 0.22rem 0.5rem;
        background: #F1F5F9;
        border-radius: 6px;
        font-size: 0.72rem;
        color: #475569;
        line-height: 1.35;
        word-break: keep-all;
        overflow-wrap: anywhere;
    }

    /* Mobile Optimization: Galaxy S / Fold Outer & iPhone Pro / Pro Max (360px - 768px) */
    @media (max-width: 768px) {
        .block-container {
            padding-top: 3.4rem !important;
            padding-left: 0.75rem !important;
            padding-right: 0.75rem !important;
            padding-bottom: 4.5rem !important;
        }
        .app-title {
            font-size: 1.38rem;
        }
        .fx-trend-card {
            padding: 0.55rem 0.65rem;
        }
        .fx-trend-grid {
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 0.45rem;
        }
        .fx-stat-today {
            grid-column: span 2;
        }
        .fx-stat-cell {
            padding: 0.42rem 0.55rem;
        }
        .fx-stat-val {
            font-size: 0.98rem;
        }
        .fx-stat-today .fx-stat-val {
            font-size: 1.08rem;
        }
        .fx-delta-pill {
            font-size: 0.67rem;
            padding: 0.05rem 0.35rem;
        }
        .fx-tip-row {
            font-size: 0.76rem;
            padding: 0.4rem 0.55rem;
        }
        .kpi-grid {
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 0.45rem;
        }
        .kpi-grid .kpi-card:last-child {
            grid-column: span 2;
        }
        .kpi-card {
            padding: 0.52rem 0.65rem;
            border-radius: 8px;
        }
        .kpi-label {
            font-size: 0.7rem;
        }
        .kpi-val {
            font-size: 1.02rem;
        }
        .kpi-sub {
            font-size: 0.67rem;
        }
        .fx-prod-row {
            flex-direction: column;
            align-items: flex-start;
            gap: 0.14rem;
            padding: 0.28rem 0.48rem;
            font-size: 0.78rem;
        }
        .fx-prod-name {
            white-space: normal;
            overflow: visible;
            text-overflow: clip;
        }
        .info-card {
            min-height: auto;
        }
        button[kind="primary"], button[kind="secondary"], [data-testid="stPopover"] button {
            min-height: 44px !important;
            border-radius: 9px !important;
        }
        input, textarea, select {
            font-size: 16px !important;
        }
        a.mailto-btn, a.mailto-btn:link, a.mailto-btn:visited {
            display: block;
            text-align: center;
            width: 100%;
            padding: 0.6rem 0.85rem;
        }
        .chat-hero {
            padding: 0.65rem 0.8rem;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _init_session_state() -> None:
    defaults: dict[str, Any] = {
        "fx_force_refresh": False,
        "custom_notes": {},
        "custom_note_versions": {},
        "ai_note_meta": {},
        "chat_history": [],
        "last_selected_customer_id": None,
        "selection_started_at": time.perf_counter(),
        "last_send_result": None,
        "session_dm_logs": None,
        "pending_toast": None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _customer_option_label(cust: dict[str, Any], eligible: bool) -> str:
    badge = "발송 가능" if eligible else "🚫 발송 제한"
    return f"{cust['customer_id']} · {cust['name']} [{cust['customer_type']} / {badge}]"


def _format_dm_logs_df(dm_logs: list[dict[str, Any]]) -> pd.DataFrame:
    rows = []
    for entry in reversed(dm_logs):
        rows.append(
            {
                "발송시각": entry.get("timestamp_kst", ""),
                "거래처명": f"{entry.get('customer_id', '')} {entry.get('customer_name', '')}".strip(),
                "DM 유형": entry.get("dm_type", ""),
                "수신 주소": entry.get("recipient", ""),
                "적용 환율": f"{float(entry.get('fx_rate_krw') or 0):,.2f}원",
                "P03 단가": f"{int(entry.get('p03_applied_price_krw') or 0):,}원",
                "상태": entry.get("status", ""),
                "처리시간": f"{float(entry.get('elapsed_seconds') or 0):.1f}초",
                "발송 채널": entry.get("delivery_channel", ""),
            }
        )
    return pd.DataFrame(rows)


def _run_chat_query(
    q_text: str,
    db_state: dict[str, Any],
    fx_snapshot: dict[str, Any],
    pricing_rows: list[dict[str, Any]],
    selected_cid: str,
    force_offline: bool,
    ref_date: Any,
) -> None:
    res = answer_sales_dm_question(
        question=q_text,
        db_state=db_state,
        fx_snapshot=fx_snapshot,
        pricing_rows=pricing_rows,
        selected_customer_id=selected_cid,
        chat_history=st.session_state["chat_history"],
        offline=force_offline,
        reference_date=ref_date,
    )
    st.session_state["chat_history"].append({"role": "user", "content": q_text})
    st.session_state["chat_history"].append(
        {
            "role": "assistant",
            "content": res["answer"],
            "citations": res["citations"],
            "used_live_llm": res["used_live_llm"],
        }
    )
    st.rerun()


def main() -> None:
    _init_session_state()

    if st.session_state["pending_toast"]:
        st.toast(st.session_state["pending_toast"], icon="🚀")
        st.session_state["pending_toast"] = None

    db_state = load_all_data(DEFAULT_DATA_DIR)
    settings = db_state["settings"]
    customers = db_state["customers"]
    products = db_state["products"]
    templates = db_state["templates"]

    if st.session_state["session_dm_logs"] is None:
        st.session_state["session_dm_logs"] = list(db_state["dm_logs"])
    elif len(db_state["dm_logs"]) > len(st.session_state["session_dm_logs"]):
        st.session_state["session_dm_logs"] = list(db_state["dm_logs"])

    dm_logs = st.session_state["session_dm_logs"]
    ref_date = datetime.now(KST).date()

    # --- Top Header + Compact Controls Popover (keeps sidebar collapsed for full width) ---
    head_l, head_r = st.columns([4.2, 1.2], gap="small")
    with head_l:
        st.markdown('<div class="app-title">📨 Sales DM Copilot</div>', unsafe_allow_html=True)
    with head_r:
        with st.popover("⚙️ 환율 · 발송 설정", use_container_width=True):
            if st.button("🔄 09:00 기준 환율 새로고침", use_container_width=True):
                st.session_state["fx_force_refresh"] = True

            sim_enabled = st.toggle("환율 변동 시뮬레이션", value=False)
            sim_rate = None
            if sim_enabled:
                sim_rate = st.slider(
                    "시뮬레이션 USD/KRW 환율 (원)",
                    min_value=1300,
                    max_value=1650,
                    value=1550,
                    step=10,
                )

            st.divider()
            test_mode = st.toggle("테스트 모드 (안전 발송)", value=bool(settings.get("test_mode", False)))
            default_test_email = get_api_key("TEST_RECIPIENT") or str(
                settings.get("test_recipient") or "test@example.com"
            )
            test_recipient_input = default_test_email
            if test_mode:
                test_recipient_input = st.text_input("테스트 수신 이메일", value=default_test_email)
            else:
                st.warning("실제 고객 이메일 주소로 발송됩니다.")

            smtp_ready = is_smtp_configured()
            if smtp_ready:
                st.success("메일 발송: SMTP 실발송 연결됨")
            else:
                st.caption("메일 발송: 시뮬레이션 모드 (Secrets에 SMTP 설정 시 실발송)")

            st.divider()
            force_offline = st.checkbox("AI 미연결 (기본 템플릿) 모드", value=False)
            ai_live = is_nvidia_configured() and not force_offline
            st.caption("AI 엔진: " + ("NVIDIA NIM Live 연결" if ai_live else "오프라인 결정론 폴백"))

    # --- FX & Pricing Calculation ---
    fx_snapshot = get_daily_fx_rate(
        data_dir=DEFAULT_DATA_DIR,
        force_refresh=bool(st.session_state.pop("fx_force_refresh", False)),
        offline=force_offline,
        simulated_rate=sim_rate,
        fallback_rate=float(settings.get("fallback_fx_rate") or 1470.0),
    )
    baseline_fx = float(settings.get("fallback_fx_rate") or 1470.0)
    markup_pct = float(settings.get("default_markup_pct") or 20.0)
    pricing_rows = calculate_product_pricing(
        products=products,
        fx_rate_krw=float(fx_snapshot["rate_krw"]),
        markup_pct=markup_pct,
        baseline_fx_rate=baseline_fx,
    )

    today_sent = get_today_sent_count(dm_logs, reference_date=ref_date)
    daily_limit = int(settings.get("daily_dm_limit") or 90)

    eligible_map: dict[str, bool] = {}
    for cust in customers:
        d = build_dm_draft(cust, pricing_rows, fx_snapshot, templates, settings)
        v = validate_dm_eligibility(
            customer=cust,
            subject=d["subject"],
            body=d["body"],
            today_sent_count=today_sent,
            settings=settings,
            reference_date=ref_date,
        )
        eligible_map[cust["customer_id"]] = v["eligible"]

    eligible_count = sum(1 for ok in eligible_map.values() if ok)
    blocked_count = len(customers) - eligible_count
    fx_rows = [r for r in pricing_rows if r["is_fx_linked"]]

    rate_val = float(fx_snapshot["rate_krw"])
    trend = fx_snapshot.get("trend")
    if not isinstance(trend, dict):
        trend = compute_fx_trend_context(
            rate_val,
            fx_snapshot.get("prev_day_rate_krw"),
            fx_snapshot.get("avg_3m_rate_krw"),
        )

    def _delta_badge(
        direction: str, arrow: str, diff_val: float, pct_val: float, prefix: str, down_word: str, up_word: str
    ) -> str:
        cls = "fx-delta-down" if direction == "down" else ("fx-delta-up" if direction == "up" else "fx-delta-flat")
        if direction == "flat":
            txt = f"{arrow} {prefix} 보합"
        else:
            word = down_word if direction == "down" else up_word
            txt = f"{arrow} {prefix} {abs(diff_val):,.2f}원 {word} ({abs(pct_val):.2f}%)"
        return f'<span class="fx-delta-pill {cls}">{html.escape(txt)}</span>'

    avg_badge = _delta_badge(
        str(trend.get("vs_avg_dir", "flat")),
        str(trend.get("vs_avg_arrow", "→")),
        float(trend.get("vs_avg_diff_krw", 0.0)),
        float(trend.get("vs_avg_pct", 0.0)),
        "평균 대비",
        "낮음",
        "높음",
    )
    prev_badge = _delta_badge(
        str(trend.get("vs_prev_dir", "flat")),
        str(trend.get("vs_prev_arrow", "→")),
        float(trend.get("vs_prev_diff_krw", 0.0)),
        float(trend.get("vs_prev_pct", 0.0)),
        "어제 대비",
        "하락",
        "상승",
    )
    today_badge = _delta_badge(
        str(trend.get("vs_prev_dir", "flat")),
        str(trend.get("vs_prev_arrow", "→")),
        float(trend.get("vs_prev_diff_krw", 0.0)),
        float(trend.get("vs_prev_pct", 0.0)),
        "전일 대비",
        "하락",
        "상승",
    )

    trend_card_cls = "fx-trend-card fx-trend-sim" if fx_snapshot["status"] == "simulated" else "fx-trend-card"
    st.markdown(
        f'<div class="{trend_card_cls}">'
        f'<div class="fx-trend-grid">'
        f'<div class="fx-stat-cell">'
        f'<div class="fx-stat-label">📊 3개월 평균 환율</div>'
        f'<div class="fx-stat-val-row">'
        f'<span class="fx-stat-val">{float(trend["avg_3m_rate_krw"]):,.2f}원</span>'
        f'{avg_badge}'
        f'</div>'
        f'<div class="fx-stat-meta">최근 {int(trend.get("history_days", 90))}일 기준 평균</div>'
        f'</div>'
        f'<div class="fx-stat-cell">'
        f'<div class="fx-stat-label">🕒 전 영업일 (어제)</div>'
        f'<div class="fx-stat-val-row">'
        f'<span class="fx-stat-val">{float(trend["prev_day_rate_krw"]):,.2f}원</span>'
        f'{prev_badge}'
        f'</div>'
        f'<div class="fx-stat-meta">직전 영업일 마감 기준</div>'
        f'</div>'
        f'<div class="fx-stat-cell fx-stat-today">'
        f'<div class="fx-stat-label">💱 오늘 적용 환율 (1 USD)</div>'
        f'<div class="fx-stat-val-row">'
        f'<span class="fx-stat-val">{rate_val:,.2f}원</span>'
        f'{today_badge}'
        f'</div>'
        f'<div class="fx-stat-meta">{html.escape(str(fx_snapshot["basis_note"]))} · {html.escape(str(fx_snapshot["fixed_at_kst"]))} · <span class="fx-source-nowrap">{html.escape(str(fx_snapshot["source"]))}</span></div>'
        f'</div>'
        f'</div>'
        f'<div class="fx-tip-row">💡 <b>영업 포인트:</b> {html.escape(str(trend.get("sales_tip", "")))}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )
    if fx_snapshot.get("warning"):
        st.warning(fx_snapshot["warning"])

    remaining_limit = max(0, daily_limit - today_sent)
    mode_sub_txt = f"일일 한도 잔여 {remaining_limit}건"
    fx_prod_items: list[str] = []
    for r in fx_rows:
        diff_krw = int(r["price_diff_krw"])
        diff_note = f"{diff_krw:+,}원" if diff_krw != 0 else "기준동일"
        fx_prod_items.append(
            f'<div class="fx-prod-row">'
            f'<span class="fx-prod-name"><b>{html.escape(str(r["product_id"]))}</b> {html.escape(str(r["name"]))} '
            f'<span class="fx-prod-usd">(${float(r["cost_usd"]):.0f})</span></span>'
            f'<span class="fx-prod-price">{int(r["applied_price_krw"]):,}원 '
            f'<span class="fx-prod-diff">({html.escape(diff_note)})</span></span>'
            f'</div>'
        )
    fx_prod_rows_html = "".join(fx_prod_items)
    st.markdown(
        f'<div class="kpi-grid">'
        f'<div class="kpi-card kpi-card-metric"><div class="kpi-label">오늘 DM 발송</div>'
        f'<div class="kpi-val">{today_sent} / {daily_limit}건</div>'
        f'<div class="kpi-sub">{mode_sub_txt}</div></div>'
        f'<div class="kpi-card kpi-card-metric"><div class="kpi-label">발송 가능 고객</div>'
        f'<div class="kpi-val">{eligible_count} / {len(customers)}곳</div>'
        f'<div class="kpi-sub">발송 제한 {blocked_count}곳</div></div>'
        f'<div class="kpi-card"><div class="kpi-label">환율 연동 품목 실시간 단가 ({len(fx_rows)}종 · 기준환율 {baseline_fx:,.0f}원 대비)</div>'
        f'<div class="fx-prod-list">{fx_prod_rows_html}</div></div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    st.write("")

    # --- Main 2-Column Workspace ---
    col_main, col_chat = st.columns([1.85, 1.0], gap="medium")

    with col_main:
        tab_dm, tab_logs = st.tabs(["🚀 원클릭 DM 발송", "📜 발송 이력"])

        with tab_dm:
            customer_ids = [c["customer_id"] for c in customers]
            label_map = {
                c["customer_id"]: _customer_option_label(c, eligible_map[c["customer_id"]])
                for c in customers
            }
            selected_cid = st.selectbox(
                "1. 대상 고객 선택",
                options=customer_ids,
                format_func=lambda cid: label_map[cid],
                key="selected_customer_dropdown",
            )
            if st.session_state["last_selected_customer_id"] != selected_cid:
                st.session_state["last_selected_customer_id"] = selected_cid
                st.session_state["selection_started_at"] = time.perf_counter()

            customer = db_state["customer_map"][selected_cid]
            custom_note_override = st.session_state["custom_notes"].get(selected_cid)
            note_ver = st.session_state["custom_note_versions"].get(selected_cid, 0)

            tpl_map = {t["template_id"]: t for t in templates}
            tpl_ids = [t["template_id"] for t in templates]
            auto_tpl_id = select_template(customer, templates)["template_id"]
            tpl_widget_key = f"dm_template_select_{selected_cid}"
            active_tpl_id = st.session_state.get(tpl_widget_key, auto_tpl_id)
            if active_tpl_id not in tpl_map:
                active_tpl_id = auto_tpl_id

            base_draft = build_dm_draft(
                customer=customer,
                pricing_rows=pricing_rows,
                fx_snapshot=fx_snapshot,
                templates=templates,
                settings=settings,
                custom_note_override=custom_note_override,
                template_id_override=active_tpl_id,
            )

            # Customer Summary + Guardrail Card
            c_info, c_guard = st.columns([1.0, 1.0], gap="medium")
            with c_info:
                st.markdown("##### 📋 고객 요약")
                contact_txt = f"{customer.get('contact_name', '')} {customer.get('contact_title', '')}".strip() or "-"
                st.markdown(
                    f'<div class="info-card">'
                    f'<b>거래처</b>: <span class="info-badge">{html.escape(customer["customer_id"])}</span> '
                    f'{html.escape(customer["name"])} ({html.escape(customer["industry"])})<br/>'
                    f'<b>구분 · 유형</b>: <span class="info-badge-slate">{html.escape(customer["customer_type"])}</span> '
                    f'→ <b>{html.escape(base_draft["dm_type"])}</b> <span class="info-badge-slate">{html.escape(base_draft["template_id"])}</span><br/>'
                    f'<b>담당</b>: {html.escape(customer["rep_name"])} / 고객 {html.escape(contact_txt)}<br/>'
                    f'<b>이메일</b>: <span class="info-badge-slate info-email-badge">{html.escape(customer.get("email") or "-")}</span><br/>'
                    f'<b>누적매출</b>: {customer["total_sales"]:,}원 ({customer["sale_count"]}건) · 최근 {html.escape(customer["last_sale_date"] or "없음")}<br/>'
                    f'<b>니즈·메모</b>: {html.escape(customer.get("needs_memo") or "등록된 메모 없음")}'
                    f'</div>',
                    unsafe_allow_html=True,
                )

            # Pricing Table
            st.markdown("##### 💱 2. 기준환율 자동 반영 단가표")
            diff_col = f"{baseline_fx:,.0f}원 대비"
            price_df = pd.DataFrame(
                [
                    {
                        "코드": r["product_id"],
                        "상품명": r["name"],
                        "판매가": f"{r['applied_price_krw']:,}원",
                        "단위": r["unit"],
                        "원가기준": f"${r['cost_usd']:.0f}" if r["is_fx_linked"] else "원화고정",
                        "단위원가": f"{r['unit_cost_krw']:,}원",
                        diff_col: f"{r['price_diff_krw']:+,}원" if r["is_fx_linked"] else "-",
                        "이익률": f"{r['margin_pct']:.1f}%",
                    }
                    for r in pricing_rows
                ]
            )
            st.dataframe(
                price_df,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "코드": st.column_config.TextColumn(width="small"),
                    "단위": st.column_config.TextColumn(width="small"),
                    "원가기준": st.column_config.TextColumn(width="small"),
                    diff_col: st.column_config.TextColumn(width="small"),
                    "이익률": st.column_config.TextColumn(width="small"),
                },
            )

            # DM Draft Editor + Template Selector + AI Tone & Refine
            draft_head_l, draft_head_r = st.columns([1.5, 1.0])
            with draft_head_l:
                st.markdown("##### ✉️ 3. DM 초안 및 공식 제안서 PDF")

            sel_tpl_col, sel_tone_col = st.columns([1.35, 1.0])
            with sel_tpl_col:
                selected_tpl_id = st.selectbox(
                    "DM 템플릿 선택",
                    options=tpl_ids,
                    index=tpl_ids.index(active_tpl_id),
                    format_func=lambda tid: (
                        f"{tid} · {tpl_map[tid]['dm_type']} ({tpl_map[tid]['target_industry']})"
                        + (" ★자동 추천" if tid == auto_tpl_id else "")
                    ),
                    key=tpl_widget_key,
                )
            with sel_tone_col:
                selected_tone = st.selectbox(
                    "AI 문구 톤",
                    options=list(DM_TONE_OPTIONS),
                    key=f"ai_tone_{selected_cid}",
                )

            with draft_head_r:
                if st.button("✨ AI 맞춤 문구 다듬기", key=f"ai_refine_{selected_cid}", use_container_width=True):
                    ai_res = refine_custom_message(
                        customer=customer,
                        pricing_rows=pricing_rows,
                        fx_snapshot=fx_snapshot,
                        tone=selected_tone,
                        offline=force_offline,
                    )
                    st.session_state["custom_notes"][selected_cid] = ai_res["message"]
                    st.session_state["custom_note_versions"][selected_cid] = note_ver + 1
                    st.session_state["ai_note_meta"][selected_cid] = ai_res
                    st.rerun()

            if selected_cid in st.session_state["custom_notes"]:
                cap_col, reset_col = st.columns([1.75, 0.75], vertical_alignment="center")
                with cap_col:
                    if selected_cid in st.session_state["ai_note_meta"]:
                        meta = st.session_state["ai_note_meta"][selected_cid]
                        mode_tag = "NVIDIA NIM 생성" if meta["used_live_llm"] else "오프라인 안전 문구"
                        tone_tag = f" ({meta['tone']})" if meta.get("tone") else ""
                        st.caption(
                            f"✨ {mode_tag}{tone_tag} · 수치/변수 검증 통과"
                            + (f" ({meta['fallback_reason']})" if meta.get("fallback_reason") else "")
                        )
                with reset_col:
                    if st.button("↩️ 기본 복원", key=f"ai_reset_{selected_cid}", use_container_width=True):
                        st.session_state["custom_notes"].pop(selected_cid, None)
                        st.session_state["ai_note_meta"].pop(selected_cid, None)
                        st.session_state["custom_note_versions"][selected_cid] = note_ver + 1
                        st.rerun()

            fx_key_part = f"{float(fx_snapshot['rate_krw']):.2f}"
            subject_key = f"dm_subject_{selected_cid}_{selected_tpl_id}_{fx_key_part}_{note_ver}"
            body_key = f"dm_body_{selected_cid}_{selected_tpl_id}_{fx_key_part}_{note_ver}"

            edited_subject = st.text_input("DM 제목", value=base_draft["subject"], key=subject_key)
            edited_body = st.text_area("DM 본문 (수정 가능)", value=base_draft["body"], height=265, key=body_key)

            final_draft = {
                **base_draft,
                "subject": edited_subject,
                "body": edited_body,
            }

            validation = validate_dm_eligibility(
                customer=customer,
                subject=edited_subject,
                body=edited_body,
                today_sent_count=today_sent,
                settings=settings,
                reference_date=ref_date,
            )

            with c_guard:
                st.markdown("##### 🛡️ 발송 전 점검사항")
                for chk in validation["checks"]:
                    cls = "guard-pass" if chk["passed"] else "guard-fail"
                    icon = "✅" if chk["passed"] else "🚫"
                    st.markdown(
                        f'<div class="{cls}">{icon} <b>{html.escape(chk["label"])}</b>: {html.escape(chk["detail"])}</div>',
                        unsafe_allow_html=True,
                    )

            # Scoped Dispatch Receipt Card (shown ONLY for the currently selected customer)
            last_res = st.session_state.get("last_send_result")
            if last_res and last_res["log_entry"].get("customer_id") == selected_cid:
                entry = last_res["log_entry"]
                if last_res["ok"]:
                    mailto_href = (
                        f"mailto:{quote(str(entry['recipient']))}"
                        f"?subject={quote(str(last_res.get('mail_subject', edited_subject)))}"
                        f"&body={quote(str(last_res.get('mail_body', edited_body)))}"
                    )
                    st.markdown(
                        f'<div class="receipt-card">'
                        f'<div class="receipt-title">✅ 원클릭 DM 발송 완료 ({html.escape(entry["timestamp_kst"])})</div>'
                        f'<div class="receipt-meta">'
                        f'• <b>수신 거래처</b>: {html.escape(entry["customer_name"])} (<code>{html.escape(entry["recipient"])}</code>)<br/>'
                        f'• <b>발송 채널</b>: {html.escape(entry["delivery_channel"])}<br/>'
                        f'• <b>적용 환율 / P03 단가</b>: {entry["fx_rate_krw"]:,.2f}원 / {entry["p03_applied_price_krw"]:,}원<br/>'
                        f'• <b>첨부 제안서 PDF</b>: <code>{html.escape(entry.get("pdf_filename", ""))}</code> &nbsp;|&nbsp; '
                        f'<b>처리 시간</b>: <b>{entry["elapsed_seconds"]:.1f}초</b>'
                        f'</div>'
                        f'<a class="mailto-btn" href="{mailto_href}" target="_blank">📧 내 메일 앱에서 바로 열기</a>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
                else:
                    st.error(f"🚫 발송 차단: {'; '.join(entry.get('blocking_reasons', []))}")

            # Action Buttons: Official Proposal PDF Download + One-Click DM Send
            pdf_bytes = generate_proposal_pdf(
                customer=customer,
                dm_draft=final_draft,
                pricing_rows=pricing_rows,
                fx_snapshot=fx_snapshot,
                settings=settings,
            )
            btn_pdf, btn_send = st.columns(2)
            with btn_pdf:
                st.download_button(
                    label="📄 제안서 PDF 다운로드",
                    data=pdf_bytes,
                    file_name=f"proposal_{selected_cid}_{ref_date.isoformat()}.pdf",
                    mime="application/pdf",
                    use_container_width=True,
                )
            with btn_send:
                if st.button(
                    "🚀 원클릭 DM 발송" if validation["eligible"] else "🚫 발송 조건 미충족 (발송 불가)",
                    key="btn_one_click_send_dm",
                    type="primary",
                    disabled=not validation["eligible"],
                    use_container_width=True,
                ):
                    elapsed = max(0.1, time.perf_counter() - float(st.session_state["selection_started_at"]))
                    res = send_dm(
                        customer=customer,
                        dm_draft=final_draft,
                        pricing_rows=pricing_rows,
                        fx_snapshot=fx_snapshot,
                        settings=settings,
                        dm_logs=dm_logs,
                        data_dir=DEFAULT_DATA_DIR,
                        elapsed_seconds=elapsed,
                        reference_date=ref_date,
                        test_mode_override=test_mode,
                        test_recipient_override=test_recipient_input,
                        save_pdf=True,
                    )
                    st.session_state["session_dm_logs"] = list(res["dm_logs"])
                    st.session_state["last_send_result"] = res
                    st.session_state["selection_started_at"] = time.perf_counter()
                    if res["ok"]:
                        entry = res["log_entry"]
                        st.session_state["pending_toast"] = (
                            f"{entry['customer_name']} 발송 완료! ({entry['elapsed_seconds']:.1f}초 · P03 {entry['p03_applied_price_krw']:,}원)"
                        )
                    else:
                        st.session_state["pending_toast"] = "발송 전 점검 항목 미충족으로 발송이 제한되었습니다."
                    st.rerun()

        with tab_logs:
            st.markdown("##### 📜 DM 발송·차단 이력")
            if dm_logs:
                logs_df = _format_dm_logs_df(dm_logs)
                st.dataframe(logs_df, use_container_width=True, hide_index=True)
                st.download_button(
                    "📥 발송 이력 JSON 다운로드",
                    data=json.dumps(dm_logs, ensure_ascii=False, indent=2),
                    file_name=f"dm_logs_{ref_date.isoformat()}.json",
                    mime="application/json",
                )
            else:
                st.info("아직 발송 기록이 없습니다. '원클릭 DM 발송' 탭에서 발송 가능한 고객을 선택해 실행해 보세요.")

    # --- Right Docked Sales DB AI Chatbot ---
    with col_chat:
        st.markdown(
            '<div class="chat-hero">'
            '<div class="chat-hero-title">💬 Sales DB Copilot</div>'
            '<div class="chat-hero-sub">거래처 · 매출 · 환율 · 발송 규정 실시간 DB 질의</div>'
            '</div>',
            unsafe_allow_html=True,
        )

        engine_cls = "chat-pill chat-pill-live" if ai_live else "chat-pill chat-pill-offline"
        engine_txt = "🟢 NVIDIA NIM Live" if ai_live else "🔵 오프라인 DB 검증"
        st.markdown(
            f'<div class="chat-pill-row">'
            f'<span class="{engine_cls}">{engine_txt}</span>'
            f'<span class="chat-pill">🔗 {html.escape(customer["customer_id"])} {html.escape(customer["name"])}</span>'
            f'</div>',
            unsafe_allow_html=True,
        )

        st.caption("원클릭 빠른 질문")
        quick_buttons = [
            ("💱 환율 연동 단가", SALES_DM_QUICK_QUESTIONS[0]),
            ("🛡️ 발송 가능·제한", SALES_DM_QUICK_QUESTIONS[1]),
            ("🏢 선택 고객 요약", f"{customer['name']} 최근 거래 내역과 고객 니즈 메모 요약해줘"),
            ("🏆 매출 TOP 거래처", SALES_DM_QUICK_QUESTIONS[3]),
        ]
        qb_row1 = st.columns(2, gap="small")
        for idx in range(2):
            label, q_full = quick_buttons[idx]
            with qb_row1[idx]:
                if st.button(label, key=f"quick_q_{idx}", use_container_width=True):
                    _run_chat_query(q_full, db_state, fx_snapshot, pricing_rows, selected_cid, force_offline, ref_date)

        qb_row2 = st.columns(2, gap="small")
        for idx in range(2, 4):
            label, q_full = quick_buttons[idx]
            with qb_row2[idx - 2]:
                if st.button(label, key=f"quick_q_{idx}", use_container_width=True):
                    _run_chat_query(q_full, db_state, fx_snapshot, pricing_rows, selected_cid, force_offline, ref_date)

        chat_box_height = 420 if st.session_state["chat_history"] else 255
        chat_box = st.container(height=chat_box_height, border=True)
        with chat_box:
            if not st.session_state["chat_history"]:
                st.markdown(
                    '<div class="chat-welcome-box">'
                    '<b>안녕하세요! Sales DB Copilot입니다.</b><br/>'
                    '위의 빠른 질문 버튼을 누르거나 아래 입력창에 궁금한 내용을 적어주세요.<br/><br/>'
                    '• <i>"환율 오르면 P03·P06·P07 단가 얼마야?"</i><br/>'
                    '• <i>"이 고객 최근 거래랑 메모 알려줘"</i><br/>'
                    '• <i>"누적 매출 상위 거래처 TOP 5 알려줘"</i>'
                    '</div>',
                    unsafe_allow_html=True,
                )
            for msg in st.session_state["chat_history"]:
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])
                    if msg["role"] == "assistant" and msg.get("citations"):
                        mode_lbl = "NVIDIA NIM" if msg.get("used_live_llm") else "오프라인 DB 검증"
                        cite_str = html.escape(" · ".join(msg["citations"]))
                        st.markdown(
                            f'<div class="chat-cite">📎 근거 ({mode_lbl}): {cite_str}</div>',
                            unsafe_allow_html=True,
                        )

        user_prompt = st.chat_input("거래처·매출·환율·발송 여부 질문...")
        if user_prompt:
            _run_chat_query(user_prompt, db_state, fx_snapshot, pricing_rows, selected_cid, force_offline, ref_date)

        if st.session_state["chat_history"]:
            if st.button("🗑️ 대화 기록 지우기", use_container_width=True):
                st.session_state["chat_history"] = []
                st.rerun()


if __name__ == "__main__":
    main()
