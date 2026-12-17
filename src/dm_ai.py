"""AI custom DM copy refiner with strict numeric/placeholder grounding verification."""

from __future__ import annotations

import re
from typing import Any, Iterable

from src.llm_client import call_nvidia_chat, is_nvidia_configured

_UNRESOLVED_TOKEN_RE = re.compile(r"\{[^{}]+\}")
_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _extract_allowed_numbers(
    customer: dict[str, Any],
    pricing_rows: list[dict[str, Any]],
    fx_snapshot: dict[str, Any],
) -> set[float]:
    """Collect every verified number from customer profile, FX rate, and pricing table."""
    allowed: set[float] = {
        float(fx_snapshot.get("rate_krw") or 1470.0),
        round(float(fx_snapshot.get("rate_krw") or 1470.0)),
    }
    trend = fx_snapshot.get("trend")
    if isinstance(trend, dict):
        allowed.add(3.0)
        for key in (
            "current_rate_krw",
            "prev_day_rate_krw",
            "avg_3m_rate_krw",
            "vs_prev_diff_krw",
            "vs_prev_pct",
            "vs_avg_diff_krw",
            "vs_avg_pct",
        ):
            val = trend.get(key)
            if val is not None:
                allowed.add(abs(float(val)))
                allowed.add(round(abs(float(val))))
        for token in _NUMBER_RE.findall(str(trend.get("sales_tip") or "")):
            try:
                allowed.add(float(token.replace(",", "")))
            except ValueError:
                continue
    for opt_key in ("prev_day_rate_krw", "avg_3m_rate_krw"):
        if fx_snapshot.get(opt_key) is not None:
            allowed.add(float(fx_snapshot[opt_key]))
            allowed.add(round(float(fx_snapshot[opt_key])))
    for row in pricing_rows:
        allowed.add(float(row["applied_price_krw"]))
        allowed.add(float(row["unit_cost_krw"]))
        allowed.add(float(row["margin_pct"]))
        if row.get("cost_usd") is not None:
            allowed.add(float(row["cost_usd"]))

    for text_field in (
        str(customer.get("needs_memo") or ""),
        str(customer.get("custom_note") or ""),
        str(customer.get("main_products") or ""),
    ):
        for token in _NUMBER_RE.findall(text_field):
            try:
                allowed.add(float(token.replace(",", "")))
            except ValueError:
                continue
    return allowed


def verify_dm_grounding(
    text: str,
    allowed_numbers: Iterable[float],
) -> tuple[bool, list[str]]:
    """Verify AI-generated DM copy has no empty text, placeholders, or ungrounded numbers."""
    cleaned = str(text or "").strip()
    issues: list[str] = []

    if not cleaned:
        issues.append("생성된 맞춤 문구가 비어 있습니다.")
        return False, issues

    unresolved = _UNRESOLVED_TOKEN_RE.findall(cleaned)
    if unresolved:
        issues.append(f"미치환 변수 포함: {', '.join(unresolved)}")

    allowed_set = {round(float(n), 2) for n in allowed_numbers}
    for raw_num in _NUMBER_RE.findall(cleaned):
        try:
            val = round(float(raw_num.replace(",", "")), 2)
        except ValueError:
            continue
        if val not in allowed_set:
            issues.append(f"근거 DB에 없는 수치 감지: {raw_num}")

    return len(issues) == 0, issues


def _build_offline_custom_note(
    customer: dict[str, Any],
    pricing_rows: list[dict[str, Any]],
    fx_snapshot: dict[str, Any],
) -> str:
    """Build deterministic customer-specific DM note without external LLM."""
    industry = customer.get("industry", "귀사")
    needs = str(customer.get("needs_memo") or "").strip()
    base_note = str(customer.get("custom_note") or "").strip()
    main_products = str(customer.get("main_products") or "").strip()
    rate = float(fx_snapshot.get("rate_krw") or 1470.0)
    p03 = next((r for r in pricing_rows if r["product_id"] == "P03"), None)

    parts: list[str] = []
    if base_note:
        parts.append(base_note)
    elif needs:
        parts.append(f"말씀 주신 '{needs}' 일정과 요구사항에 맞춰 {industry} 맞춤형 제안안을 준비했습니다.")
    else:
        parts.append(f"{industry} 업종 환경에 맞춘 최적 상품 구성과 운영 지원 방안을 함께 제안드립니다.")

    if p03 and ("수입" in main_products or customer.get("customer_type") == "매출 고객"):
        parts.append(
            f"금일 확정 기준환율({rate:,.2f}원)이 반영된 {p03['name']} 단가({int(p03['applied_price_krw']):,}원) 기준으로 "
            "납기 및 견적 조건을 안정적으로 안내해 드립니다."
        )
    trend = fx_snapshot.get("trend")
    if isinstance(trend, dict) and trend.get("sales_tip"):
        parts.append(str(trend["sales_tip"]))
    return " ".join(parts).strip()


def refine_custom_message(
    customer: dict[str, Any],
    pricing_rows: list[dict[str, Any]],
    fx_snapshot: dict[str, Any],
    tone: str = "정중한 B2B 제안",
    offline: bool = False,
) -> dict[str, Any]:
    """Generate personalized DM paragraph via NVIDIA NIM with grounding guard and offline fallback."""
    allowed_nums = _extract_allowed_numbers(customer, pricing_rows, fx_snapshot)
    p03 = next((r for r in pricing_rows if r["product_id"] == "P03"), None)
    rate = float(fx_snapshot.get("rate_krw") or 1470.0)

    trend = fx_snapshot.get("trend")
    trend_lines = ""
    if isinstance(trend, dict) and trend.get("prev_day_rate_krw") and trend.get("avg_3m_rate_krw"):
        trend_lines = (
            f"- 전 영업일 환율: {float(trend['prev_day_rate_krw']):,.2f}원 "
            f"({trend.get('vs_prev_arrow', '→')} {abs(float(trend.get('vs_prev_diff_krw', 0))):,.2f}원 / "
            f"{abs(float(trend.get('vs_prev_pct', 0))):.2f}%)\n"
            f"- 3개월 평균 환율: {float(trend['avg_3m_rate_krw']):,.2f}원 "
            f"({trend.get('vs_avg_arrow', '→')} {abs(float(trend.get('vs_avg_diff_krw', 0))):,.2f}원 / "
            f"{abs(float(trend.get('vs_avg_pct', 0))):.2f}%)\n"
            f"- 환율 영업 포인트: {trend.get('sales_tip', '')}\n"
        )

    if not offline and is_nvidia_configured():
        system_prompt = (
            "당신은 B2B 영업팀의 맞춤형 DM 문구 작성 어시스턴트입니다.\n"
            "규칙:\n"
            "1. 제공된 고객 정보·니즈 메모·기준환율·환율 추세·단가 수치만 바탕으로 2~3문장의 자연스러운 한국어 맞춤 문구만 출력하세요.\n"
            "2. 제공되지 않은 할인율(%), 가격, 일정 숫자를 절대 새로 지어내지 마세요.\n"
            "3. {거래처명} 같은 중괄호 변수를 남기지 마세요. 제목이나 인사말, 수신거부 문구는 빼고 본문 중간에 들어갈 맞춤 문구만 작성하세요."
        )
        user_prompt = (
            f"- 거래처명: {customer.get('name')}\n"
            f"- 업종: {customer.get('industry')}\n"
            f"- 고객구분: {customer.get('customer_type')}\n"
            f"- 주요 관심 상품: {customer.get('main_products') or '전체 상품'}\n"
            f"- 고객 니즈·메모: {customer.get('needs_memo') or '없음'}\n"
            f"- 기존 맞춤 문구: {customer.get('custom_note') or '없음'}\n"
            f"- 오늘 기준환율: {rate:,.2f}원 ({fx_snapshot.get('fixed_at_kst')})\n"
            f"{trend_lines}"
            f"- 수입 부품 세트(P03) 적용가: {int(p03['applied_price_krw']):,}원\n"
            f"- 요청 톤: {tone}"
        )
        try:
            generated = call_nvidia_chat(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
                max_tokens=300,
            )
            ok, issues = verify_dm_grounding(generated, allowed_nums)
            if ok:
                return {
                    "message": generated,
                    "used_live_llm": True,
                    "grounding_passed": True,
                    "fallback_reason": "",
                }
            fallback_msg = _build_offline_custom_note(customer, pricing_rows, fx_snapshot)
            return {
                "message": fallback_msg,
                "used_live_llm": False,
                "grounding_passed": True,
                "fallback_reason": f"AI 출력 검증 실패로 안전 문구로 전환 ({'; '.join(issues)})",
            }
        except Exception as exc:
            fallback_msg = _build_offline_custom_note(customer, pricing_rows, fx_snapshot)
            return {
                "message": fallback_msg,
                "used_live_llm": False,
                "grounding_passed": True,
                "fallback_reason": f"NVIDIA NIM 호출 실패로 오프라인 문구 전환 ({exc})",
            }

    return {
        "message": _build_offline_custom_note(customer, pricing_rows, fx_snapshot),
        "used_live_llm": False,
        "grounding_passed": True,
        "fallback_reason": "",
    }
