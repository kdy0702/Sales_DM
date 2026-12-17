"""Sales DB AI Assistant Chatbot ported and streamlined from sales-agent-automation."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Sequence

from src.dm_engine import build_dm_draft, validate_dm_eligibility
from src.llm_client import call_nvidia_chat, is_nvidia_configured

KST = timezone(timedelta(hours=9))

SALES_DM_QUICK_QUESTIONS: list[str] = [
    "오늘 기준환율과 환율 연동 품목(P03·P06·P07) 판매단가 알려줘",
    "지금 DM 발송 가능한 고객과 발송 제한 고객 사유 정리해줘",
    "가나산업 최근 거래 내역과 고객 니즈 메모 요약해줘",
    "누적 매출 상위 TOP 5 거래처와 주요 구매 상품 정리해줘",
]

# NOTE: Unlike the legacy Superstore chatbot, FX ("환율") is a core in-scope domain here.
_IN_SCOPE_TERMS: tuple[str, ...] = (
    "영업",
    "세일즈",
    "매출",
    "상위",
    "top",
    "순위",
    "이익",
    "이익률",
    "마진",
    "할인",
    "견적",
    "단가",
    "원가",
    "가산율",
    "환율",
    "달러",
    "usd",
    "krw",
    "수입",
    "부품",
    "센서",
    "라이선스",
    "p03",
    "p06",
    "p07",
    "dm",
    "메일",
    "이메일",
    "제안서",
    "템플릿",
    "맞춤",
    "문구",
    "발송",
    "차단",
    "제한",
    "점검",
    "가드레일",
    "가능",
    "동의",
    "수신",
    "고객",
    "거래처",
    "거래",
    "니즈",
    "메모",
    "상품",
    "패키지",
    "서비스",
    "담당자",
    "김영업",
    "이영업",
    "박영업",
    "kpi",
    "시간",
    "오류율",
)

_OUT_OF_SCOPE_HINTS: tuple[str, ...] = (
    "출장비",
    "숙박비",
    "항공권",
    "법인카드",
    "식대",
    "야근수당",
    "연차",
    "반차",
    "휴가",
    "병가",
    "경조사",
    "복리후생",
    "주차",
    "기숙사",
    "날씨",
    "주가",
    "코스피",
    "레시피",
    "맛집",
)

_SELECTED_REF_TERMS: tuple[str, ...] = (
    "이 고객",
    "선택한 고객",
    "선택된 고객",
    "해당 고객",
    "해당 거래처",
    "이 거래처",
    "여기",
)


def _match_customers_in_question(
    question: str,
    customers: Sequence[dict[str, Any]],
    selected_customer_id: str | None,
) -> tuple[list[dict[str, Any]], bool]:
    """Identify customers explicitly named or referenced via '이 고객' in the query."""
    q_lower = question.lower()
    matched: list[dict[str, Any]] = []
    seen: set[str] = set()

    for cust in customers:
        cid = cust["customer_id"]
        short_name = cust["name"].replace("(예시)", "").strip()
        if cid.lower() in q_lower or (short_name and short_name.lower() in q_lower):
            if cid not in seen:
                matched.append(cust)
                seen.add(cid)

    has_selected_ref = any(tok in q_lower for tok in _SELECTED_REF_TERMS)
    if (has_selected_ref or not matched) and selected_customer_id:
        if has_selected_ref:
            for cust in customers:
                if cust["customer_id"] == selected_customer_id and cust["customer_id"] not in seen:
                    matched.append(cust)
                    seen.add(cust["customer_id"])

    return matched, has_selected_ref


def _is_question_in_scope(
    question: str,
    matched_customers: Sequence[dict[str, Any]],
    has_selected_ref: bool,
) -> bool:
    """Block clearly out-of-scope general/HR queries while keeping all Sales DM queries open."""
    q_lower = question.lower().strip()
    if not q_lower:
        return False

    has_sales_term = (
        any(term in q_lower for term in _IN_SCOPE_TERMS)
        or bool(matched_customers)
        or has_selected_ref
    )
    has_non_sales_hint = any(hint in q_lower for hint in _OUT_OF_SCOPE_HINTS)

    if has_non_sales_hint and not has_sales_term:
        return False
    return has_sales_term


def _evaluate_all_customers(
    db_state: dict[str, Any],
    fx_snapshot: dict[str, Any],
    pricing_rows: list[dict[str, Any]],
    reference_date: date,
) -> list[dict[str, Any]]:
    """Compute DM eligibility for every customer deterministically."""
    templates = db_state.get("templates", [])
    settings = db_state.get("settings", {})
    results: list[dict[str, Any]] = []
    for cust in db_state.get("customers", []):
        draft = build_dm_draft(cust, pricing_rows, fx_snapshot, templates, settings)
        val = validate_dm_eligibility(
            customer=cust,
            subject=draft["subject"],
            body=draft["body"],
            today_sent_count=0,
            settings=settings,
            reference_date=reference_date,
        )
        results.append({"customer": cust, "validation": val, "draft": draft})
    return results


def _build_sales_db_evidence(
    db_state: dict[str, Any],
    fx_snapshot: dict[str, Any],
    pricing_rows: list[dict[str, Any]],
    matched_customers: Sequence[dict[str, Any]],
    selected_customer_id: str | None,
    reference_date: date,
) -> tuple[str, list[str], dict[str, Any]]:
    """Assemble deterministic JSON DB facts for grounding the LLM or offline response."""
    summary = db_state.get("summary", {})
    settings = db_state.get("settings", {})
    evals = _evaluate_all_customers(db_state, fx_snapshot, pricing_rows, reference_date)
    eval_map = {item["customer"]["customer_id"]: item for item in evals}

    eligible_items = [item for item in evals if item["validation"]["eligible"]]
    blocked_items = [item for item in evals if not item["validation"]["eligible"]]

    trend = fx_snapshot.get("trend")
    evidence_lines: list[str] = [
        "[환율 및 단가 현황 (fx_engine)]",
        f"- 적용 환율: 1 USD = {float(fx_snapshot.get('rate_krw') or 1470):,.2f}원 "
        f"({fx_snapshot.get('fixed_at_kst', '')} · {fx_snapshot.get('basis_note', '')} · 출처: {fx_snapshot.get('source', '')})",
    ]
    if isinstance(trend, dict) and trend.get("prev_day_rate_krw") and trend.get("avg_3m_rate_krw"):
        evidence_lines.append(
            f"- 환율 추이 비교: 전 영업일 {float(trend['prev_day_rate_krw']):,.2f}원 대비 "
            f"{trend.get('vs_prev_arrow', '→')} {abs(float(trend.get('vs_prev_diff_krw', 0))):,.2f}원({float(trend.get('vs_prev_pct', 0)):+.2f}%) · "
            f"3개월 평균 {float(trend['avg_3m_rate_krw']):,.2f}원 대비 "
            f"{trend.get('vs_avg_arrow', '→')} {abs(float(trend.get('vs_avg_diff_krw', 0))):,.2f}원({float(trend.get('vs_avg_pct', 0)):+.2f}%)"
        )
        if trend.get("sales_tip"):
            evidence_lines.append(f"- 환율 영업 포인트: {trend['sales_tip']}")
    for row in pricing_rows:
        if row["is_fx_linked"]:
            evidence_lines.append(
                f"- {row['product_id']} {row['name']} (단위: {row['unit']}): "
                f"고객 안내용 공식 판매단가 {row['applied_price_krw']:,}원/{row['unit']} | "
                f"내부 단위원가 {row['unit_cost_krw']:,}원/{row['unit']} (USD ${row['cost_usd']:.0f} × 적용환율) | "
                f"기준 1,470원 대비 {row['price_diff_krw']:+,}원 | "
                f"예상 이익률 {row['margin_pct']:.1f}% (미반영 시 {row['old_price_margin_pct']:.1f}%)"
            )
        else:
            evidence_lines.append(
                f"- {row['product_id']} {row['name']} (단위: {row['unit']}): "
                f"고객 안내용 공식 판매단가 {row['applied_price_krw']:,}원/{row['unit']} | "
                f"내부 단위원가 {row['unit_cost_krw']:,}원/{row['unit']} (이익률 {row['margin_pct']:.1f}%)"
            )

    evidence_lines.append("\n[DM 발송 전 점검 현황]")
    evidence_lines.append(
        f"- 발송 가능 ({len(eligible_items)}곳): "
        + ", ".join(f"{it['customer']['customer_id']} {it['customer']['name']}" for it in eligible_items)
    )
    for it in blocked_items:
        cust = it["customer"]
        reasons = "; ".join(it["validation"]["blocking_reasons"])
        evidence_lines.append(f"- 발송 제한 {cust['customer_id']} {cust['name']}: {reasons}")

    target_customers = list(matched_customers)
    if not target_customers and selected_customer_id and selected_customer_id in db_state.get("customer_map", {}):
        target_customers = [db_state["customer_map"][selected_customer_id]]

    if target_customers:
        evidence_lines.append("\n[관련 거래처 상세]")
        for cust in target_customers[:4]:
            ev = eval_map.get(cust["customer_id"], {})
            val = ev.get("validation", {})
            status_txt = "발송 가능" if val.get("eligible") else f"발송 제한 ({'; '.join(val.get('blocking_reasons', []))})"
            evidence_lines.append(
                f"- {cust['customer_id']} {cust['name']} ({cust['industry']} · {cust['customer_type']} · 담당 {cust['rep_name']}): "
                f"누적매출 {cust['total_sales']:,}원 ({cust['sale_count']}건), 최근거래 {cust['last_sale_date'] or '없음'}, "
                f"주요상품 [{cust.get('main_products') or '-'}], 니즈메모 [{cust.get('needs_memo') or '-'}], "
                f"DM 상태 [{status_txt}]"
            )
            for s in cust.get("recent_sales", [])[:3]:
                evidence_lines.append(
                    f"  · {s['trade_date']} | {s['product_name']} {s['quantity']}개 | {s['revenue']:,}원"
                )

    top_customers = list(summary.get("top_customers") or [])[:5]
    evidence_lines.append("\n[누적 매출 상위 거래처 TOP 5]")
    for rank, cust in enumerate(top_customers, start=1):
        evidence_lines.append(
            f"- {rank}위 {cust['customer_id']} {cust['name']} ({cust['industry']}): "
            f"누적매출 {cust['total_sales']:,}원 ({cust['sale_count']}건) | "
            f"주요상품 [{cust.get('main_products') or '-'}] | 담당 {cust['rep_name']}"
        )

    evidence_lines.append(
        f"\n[운영 기준] 일일 DM 한도 {settings.get('daily_dm_limit', 90)}건, "
        f"테스트 모드 {'ON' if settings.get('test_mode', True) else 'OFF'}"
    )

    citations = [
        "data/customers.json",
        "data/products.json",
        "data/sales.json",
        "fx_engine (Daily 09:00 KST Lock)",
        "dm_engine (발송 전 점검 규칙)",
    ]
    ctx = {
        "eligible_items": eligible_items,
        "blocked_items": blocked_items,
        "target_customers": target_customers,
        "top_customers": top_customers,
        "total_revenue": int(summary.get("total_revenue") or 0),
    }
    return "\n".join(evidence_lines), citations, ctx


def _build_offline_dm_answer(
    question: str,
    fx_snapshot: dict[str, Any],
    pricing_rows: list[dict[str, Any]],
    ctx: dict[str, Any],
) -> str:
    """Deterministic Sales DB answer when NVIDIA NIM key is missing or offline."""
    q_lower = question.lower()
    sections: list[str] = ["**Sales DB 실시간 조회 결과입니다.**"]

    wants_fx = any(k in q_lower for k in ("환율", "달러", "usd", "단가", "p03", "p06", "p07", "수입", "센서", "라이선스", "마진", "원가"))
    wants_dm = any(k in q_lower for k in ("발송", "차단", "제한", "점검", "가능", "동의", "가드레일", "dm", "수신"))
    wants_top_sales = any(k in q_lower for k in ("상위", "top", "순위", "매출"))
    target_customers = ctx.get("target_customers") or []

    if wants_fx:
        rate = float(fx_snapshot.get("rate_krw") or 1470.0)
        trend = fx_snapshot.get("trend")
        trend_md = ""
        if isinstance(trend, dict) and trend.get("prev_day_rate_krw") and trend.get("avg_3m_rate_krw"):
            trend_md = (
                f"\n- **전 영업일 대비**: {float(trend['prev_day_rate_krw']):,.2f}원 → "
                f"**{trend.get('vs_prev_arrow', '→')} {abs(float(trend.get('vs_prev_diff_krw', 0))):,.2f}원 ({float(trend.get('vs_prev_pct', 0)):+.2f}%)**"
                f"\n- **3개월 평균 대비**: {float(trend['avg_3m_rate_krw']):,.2f}원 → "
                f"**{trend.get('vs_avg_arrow', '→')} {abs(float(trend.get('vs_avg_diff_krw', 0))):,.2f}원 ({float(trend.get('vs_avg_pct', 0)):+.2f}%)**"
                f"\n- **영업 포인트**: {trend.get('sales_tip', '')}"
            )
        sections.append(
            f"\n**1) 기준환율 및 적용 단가**\n"
            f"- 적용 환율: **1 USD = {rate:,.2f}원** ({fx_snapshot.get('fixed_at_kst', '')} · {fx_snapshot.get('basis_note', '')})"
            f"{trend_md}"
        )
        for row in pricing_rows:
            if row["is_fx_linked"]:
                sections.append(
                    f"- **{row['product_id']} {row['name']}**: 원가 ${row['cost_usd']:.0f} ({row['unit_cost_krw']:,}원/{row['unit']}) → "
                    f"**판매단가 {row['applied_price_krw']:,}원/{row['unit']}** (기준 1,470원 대비 {row['price_diff_krw']:+,}원, 이익률 {row['margin_pct']:.1f}%)"
                )
            else:
                sections.append(f"- {row['product_id']} {row['name']}: 고정가 {row['applied_price_krw']:,}원/{row['unit']} (이익률 {row['margin_pct']:.1f}%)")

    if wants_dm:
        eligible = ctx["eligible_items"]
        blocked = ctx["blocked_items"]
        sections.append(
            f"\n**{'2' if wants_fx else '1'}) DM 발송 가능 / 발송 제한 현황**\n"
            f"- **발송 가능 ({len(eligible)}곳)**: "
            + ", ".join(f"{it['customer']['name']}({it['customer']['dm_type']})" for it in eligible)
        )
        for it in blocked:
            c = it["customer"]
            sections.append(f"- **발송 제한 · {c['customer_id']} {c['name']}**: {'; '.join(it['validation']['blocking_reasons'])}")

    if target_customers and not (wants_top_sales and "top" in q_lower):
        sections.append("\n**거래처 상세 및 최근 거래**")
        for cust in target_customers[:3]:
            sections.append(
                f"- **{cust['customer_id']} {cust['name']}** ({cust['industry']} · {cust['customer_type']} · 담당 {cust['rep_name']})\n"
                f"  · 누적매출: {cust['total_sales']:,}원 ({cust['sale_count']}건) | 최근거래일: {cust['last_sale_date'] or '없음'}\n"
                f"  · 주요상품: {cust.get('main_products') or '-'} | 니즈·메모: {cust.get('needs_memo') or '-'}"
            )
            for s in cust.get("recent_sales", [])[:3]:
                sections.append(
                    f"  · {s['trade_date']} | {s['product_name']} {s['quantity']}개 | {s['revenue']:,}원"
                )

    if wants_top_sales:
        top_customers = ctx.get("top_customers") or []
        sections.append(
            f"\n**누적 매출 상위 거래처 TOP {len(top_customers)}** (전체 누적 매출 {ctx.get('total_revenue', 0):,}원)"
        )
        for rank, cust in enumerate(top_customers, start=1):
            sections.append(
                f"- **{rank}위 · {cust['customer_id']} {cust['name']}** ({cust['industry']}): "
                f"**{cust['total_sales']:,}원** ({cust['sale_count']}건) · 주요상품 {cust.get('main_products') or '-'}"
            )

    if len(sections) == 1:
        rate = float(fx_snapshot.get("rate_krw") or 1470.0)
        fx_rows = [r for r in pricing_rows if r["is_fx_linked"]]
        fx_summary = ", ".join(f"{r['product_id']} {r['applied_price_krw']:,}원" for r in fx_rows)
        sections.append(
            f"\n- **금일 기준환율**: {rate:,.2f}원 ({fx_snapshot.get('fixed_at_kst', '')})"
            + (f" → 환율 연동 3종({fx_summary})" if fx_summary else "")
        )
        sections.append(
            f"- **DM 발송 가능**: {len(ctx['eligible_items'])}곳 / **발송 제한**: {len(ctx['blocked_items'])}곳"
        )
        sections.append(
            f"- **전체 누적 매출**: {ctx.get('total_revenue', 0):,}원 (상위 거래처 {len(ctx.get('top_customers', []))}곳)"
        )

    return "\n".join(sections)


def answer_sales_dm_question(
    question: str,
    db_state: dict[str, Any],
    fx_snapshot: dict[str, Any],
    pricing_rows: list[dict[str, Any]],
    selected_customer_id: str | None = None,
    chat_history: Sequence[dict[str, str]] | None = None,
    offline: bool = False,
    reference_date: date | None = None,
) -> dict[str, Any]:
    """Answer a sales rep's DB/FX/DM question strictly grounded in local JSON DB."""
    clean_q = (question or "").strip()
    if not clean_q:
        return {
            "answer": "질문을 입력하시면 거래처·매출·기준환율·DM 발송 가능 여부를 바로 안내해 드립니다.",
            "citations": [],
            "in_scope": False,
            "used_live_llm": False,
            "matched_customers": [],
        }

    ref_date = reference_date or datetime.now(KST).date()
    customers = db_state.get("customers", [])
    matched_customers, has_selected_ref = _match_customers_in_question(
        clean_q, customers, selected_customer_id
    )

    if not _is_question_in_scope(clean_q, matched_customers, has_selected_ref):
        return {
            "answer": (
                "죄송합니다. 현재 **Sales DB 어시스턴트**는 거래처·매출·미수금·기준환율·DM 발송 규정 관련 질문만 지원합니다.\n\n"
                "- 사내 DB에 없는 외부 정보(날씨·주가·일반 복리후생 등)는 혼선을 막기 위해 답변을 제한했습니다."
            ),
            "citations": [],
            "in_scope": False,
            "used_live_llm": False,
            "matched_customers": [],
        }

    evidence_block, citations, ctx = _build_sales_db_evidence(
        db_state=db_state,
        fx_snapshot=fx_snapshot,
        pricing_rows=pricing_rows,
        matched_customers=matched_customers,
        selected_customer_id=selected_customer_id,
        reference_date=ref_date,
    )

    used_live_llm = False
    answer_text = ""
    if not offline and is_nvidia_configured():
        history_msgs: list[dict[str, str]] = []
        for msg in (chat_history or [])[-4:]:
            role = msg.get("role")
            content = str(msg.get("content") or "").strip()
            if role in ("user", "assistant") and content:
                history_msgs.append({"role": role, "content": content[:500]})

        system_prompt = (
            "당신은 영업팀을 지원하는 'Sales DB AI 어시스턴트'입니다.\n"
            "원칙:\n"
            "1. 반드시 아래 제공된 Sales DB 실측 데이터와 환율/DM 규정 근거만 사용해 답변하세요.\n"
            "2. DB에 없는 거래처, 매출 숫자, 단가, 동의 날짜를 절대 지어내지 마세요(환각 금지).\n"
            "3. 좁은 사이드 챗봇 창에 표시되므로 큰 마크다운 제목(#, ##, ###)은 쓰지 말고 **굵은 소제목**과 짧은 글머리 기호(-)로 간결하게 정리하세요.\n"
            "4. 핵심 답변을 첫 1~2문장으로 먼저 제시한 뒤, 필요한 근거 수치를 항목별로 보여주세요.\n"
            "5. 단가·가격 질문 시 '고객 안내용 공식 판매단가(예: 223,200원/박스)'와 '내부 단위원가(예: 186,000원/박스)'를 절대 혼동하지 말고, 반드시 판매단가와 정확한 단위(박스·세트·회·월)를 우선 답변하세요."
        )
        user_prompt = (
            f"[Sales DB 실측 데이터 및 규정 근거]\n{evidence_block}\n\n"
            f"[영업팀원 질문]\n{clean_q}"
        )
        try:
            answer_text = call_nvidia_chat(
                [
                    {"role": "system", "content": system_prompt},
                    *history_msgs,
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.1,
                max_tokens=900,
            )
            used_live_llm = True
        except Exception:
            used_live_llm = False

    if not answer_text:
        answer_text = _build_offline_dm_answer(
            question=clean_q,
            fx_snapshot=fx_snapshot,
            pricing_rows=pricing_rows,
            ctx=ctx,
        )

    return {
        "answer": answer_text,
        "citations": citations,
        "in_scope": True,
        "used_live_llm": used_live_llm,
        "matched_customers": [c["customer_id"] for c in matched_customers],
    }
