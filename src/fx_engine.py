"""Daily 09:00 KST FX Lock engine, API fallback chain, and product pricing calculator."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

from src.db import DEFAULT_DATA_DIR

KST = timezone(timedelta(hours=9))

KR_HOLIDAYS_2026: set[date] = {
    date(2026, 1, 1),
    date(2026, 2, 16),
    date(2026, 2, 17),
    date(2026, 2, 18),
    date(2026, 3, 1),
    date(2026, 3, 2),
    date(2026, 5, 5),
    date(2026, 5, 24),
    date(2026, 5, 25),
    date(2026, 6, 3),
    date(2026, 6, 6),
    date(2026, 8, 15),
    date(2026, 8, 17),
    date(2026, 9, 24),
    date(2026, 9, 25),
    date(2026, 9, 26),
    date(2026, 10, 3),
    date(2026, 10, 5),
    date(2026, 10, 9),
    date(2026, 12, 25),
}


def _is_business_day(d: date) -> bool:
    return d.weekday() < 5 and d not in KR_HOLIDAYS_2026


def _previous_business_day(d: date) -> date:
    cursor = d - timedelta(days=1)
    while not _is_business_day(cursor):
        cursor -= timedelta(days=1)
    return cursor


def determine_effective_business_date(now_kst: datetime | None = None) -> tuple[date, str]:
    """Determine the active FX reference business date using the Daily 09:00 KST Lock rule."""
    current = now_kst.astimezone(KST) if now_kst is not None else datetime.now(KST)
    today = current.date()

    if not _is_business_day(today):
        return _previous_business_day(today), "주말/공휴일 · 직전 영업일 확정 환율"
    if current.hour < 9:
        return _previous_business_day(today), "09:00 이전 · 직전 영업일 확정 환율"
    return today, "당일 09:00 KST 확정 기준환율"


def fetch_live_usdkrw(timeout: float = 5.0) -> tuple[float, str]:
    """Fetch live USD/KRW rate from free public FX APIs with sanity bounds."""
    endpoints = (
        ("open.er-api.com", "https://open.er-api.com/v6/latest/USD"),
        ("frankfurter.app", "https://api.frankfurter.app/latest?from=USD&to=KRW"),
    )
    last_err: Exception | None = None
    for source_name, url in endpoints:
        try:
            resp = requests.get(url, timeout=timeout)
            resp.raise_for_status()
            payload = resp.json()
            rate = float((payload.get("rates") or {}).get("KRW"))
            if 800.0 <= rate <= 2500.0:
                return round(rate, 2), source_name
            raise ValueError(f"Out-of-bounds USD/KRW rate from {source_name}: {rate}")
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"Live FX lookup failed: {last_err}")


DEFAULT_PREV_DAY_RATE = 1476.5
DEFAULT_AVG_3M_RATE = 1455.2


def fetch_historical_fx_stats(timeout: float = 5.0) -> tuple[float | None, float | None]:
    """Fetch previous business day rate and 3-month (90-day) average USD/KRW via frankfurter.app."""
    latest_resp = requests.get("https://api.frankfurter.app/latest?from=USD&to=KRW", timeout=timeout)
    latest_resp.raise_for_status()
    latest_payload = latest_resp.json()
    latest_date_str = str(latest_payload.get("date") or "").strip()
    if not latest_date_str:
        return None, None
    end_dt = date.fromisoformat(latest_date_str)
    start_dt = end_dt - timedelta(days=90)

    hist_url = f"https://api.frankfurter.app/{start_dt.isoformat()}..{end_dt.isoformat()}?from=USD&to=KRW"
    hist_resp = requests.get(hist_url, timeout=timeout)
    hist_resp.raise_for_status()
    rates_map = hist_resp.json().get("rates") or {}
    series: list[float] = []
    for day_key in sorted(rates_map.keys()):
        day_obj = rates_map.get(day_key) or {}
        if "KRW" in day_obj:
            val = float(day_obj["KRW"])
            if 800.0 <= val <= 2500.0:
                series.append(val)
    if not series:
        return None, None

    avg_3m = round(sum(series) / len(series), 2)
    prev_day = round(series[-2], 2) if len(series) >= 2 else round(series[-1], 2)
    return prev_day, avg_3m


def _calc_delta(current: float, ref: float | None) -> tuple[float, float, str, str]:
    if ref is None or ref <= 0:
        return 0.0, 0.0, "flat", "→"
    diff = round(float(current) - float(ref), 2)
    pct = round((diff / float(ref)) * 100.0, 2)
    if abs(diff) < 0.05:
        return 0.0, 0.0, "flat", "→"
    if diff < 0:
        return diff, pct, "down", "▼"
    return diff, pct, "up", "▲"


def compute_fx_trend_context(
    rate_krw: float,
    prev_day_rate_krw: float | None = None,
    avg_3m_rate_krw: float | None = None,
) -> dict[str, Any]:
    """Compute comparison deltas against previous business day & 3-month average plus a sales tip."""
    cur = round(float(rate_krw), 2)
    prev = round(float(prev_day_rate_krw), 2) if prev_day_rate_krw is not None else cur
    avg_3m = round(float(avg_3m_rate_krw), 2) if avg_3m_rate_krw is not None else cur

    prev_diff, prev_pct, prev_dir, prev_arrow = _calc_delta(cur, prev)
    avg_diff, avg_pct, avg_dir, avg_arrow = _calc_delta(cur, avg_3m)

    if prev_dir == "down" and avg_dir == "down":
        signal = "favorable_buy"
        sales_tip = (
            f"어제 대비 {abs(prev_diff):,.2f}원({abs(prev_pct):.2f}%), "
            f"3개월 평균 대비 {abs(avg_diff):,.2f}원({abs(avg_pct):.2f}%) 낮아 "
            "수입 품목 발주·견적 제안을 권유하기 가장 좋은 타이밍입니다."
        )
        customer_fx_note = (
            f"오늘 적용 환율이 전 영업일 대비 {abs(prev_diff):,.2f}원({abs(prev_pct):.2f}%), "
            f"3개월 평균 대비 {abs(avg_diff):,.2f}원({abs(avg_pct):.2f}%) 낮아져 "
            "수입·외화 연동 품목을 보다 유리한 조건으로 검토하실 수 있는 시점입니다."
        )
    elif prev_dir == "down":
        signal = "short_term_dip"
        sales_tip = (
            f"전 영업일 대비 {abs(prev_diff):,.2f}원({abs(prev_pct):.2f}%) 내려 단기 하락 구간입니다. "
            "하락분을 반영한 당일 단가로 빠른 발주 검토를 안내해 보세요."
        )
        customer_fx_note = (
            f"오늘 적용 환율이 전 영업일 대비 {abs(prev_diff):,.2f}원({abs(prev_pct):.2f}%) 하락하여, "
            "하락분이 반영된 금일 확정 단가로 부담을 낮춰 검토하실 수 있습니다."
        )
    elif prev_dir == "up" and avg_dir == "up":
        signal = "lock_before_rise"
        sales_tip = (
            f"전 영업일 대비 {abs(prev_diff):,.2f}원({abs(prev_pct):.2f}%), "
            f"3개월 평균 대비 {abs(avg_diff):,.2f}원({abs(avg_pct):.2f}%) 상승세입니다. "
            "추가 상승 전 금일 확정 단가로 조기 발주·계약 고정을 제안하세요."
        )
        customer_fx_note = (
            f"최근 환율이 전 영업일 대비 {abs(prev_diff):,.2f}원({abs(prev_pct):.2f}%), "
            f"3개월 평균 대비 {abs(avg_diff):,.2f}원({abs(avg_pct):.2f}%) 상승 흐름을 보이고 있어, "
            "추가 변동 전 금일 확정 단가 기준으로 조기 확정하시는 편이 유리합니다."
        )
    elif prev_dir == "up" and avg_dir == "down":
        signal = "mixed_favorable"
        sales_tip = (
            f"전 영업일 대비 {abs(prev_diff):,.2f}원 소폭 반등했으나 "
            f"3개월 평균 대비로는 {abs(avg_diff):,.2f}원({abs(avg_pct):.2f}%) 낮은 수준입니다. "
            "저점 구간을 활용한 발주 상담을 진행해 보세요."
        )
        customer_fx_note = (
            f"전 영업일 대비 소폭 변동은 있으나 3개월 평균 대비 {abs(avg_diff):,.2f}원({abs(avg_pct):.2f}%) 낮은 수준을 유지하고 있어, "
            "금일 확정 단가로 합리적인 발주 검토가 가능합니다."
        )
    else:
        signal = "neutral"
        sales_tip = (
            "전 영업일 및 3개월 평균과 유사한 보합 구간입니다. "
            "금일 확정 기준단가로 안정적인 납기·견적 상담을 진행하세요."
        )
        customer_fx_note = (
            "최근 환율이 안정적인 보합 흐름을 유지하고 있어, "
            "금일 확정 기준단가로 변동 부담 없이 납기와 견적 조건을 검토하실 수 있습니다."
        )

    return {
        "current_rate_krw": cur,
        "prev_day_rate_krw": prev,
        "avg_3m_rate_krw": avg_3m,
        "history_days": 90,
        "vs_prev_diff_krw": prev_diff,
        "vs_prev_pct": prev_pct,
        "vs_prev_dir": prev_dir,
        "vs_prev_arrow": prev_arrow,
        "vs_avg_diff_krw": avg_diff,
        "vs_avg_pct": avg_pct,
        "vs_avg_dir": avg_dir,
        "vs_avg_arrow": avg_arrow,
        "sales_signal": signal,
        "sales_tip": sales_tip,
        "customer_fx_note": customer_fx_note,
    }


def _read_fx_cache(cache_path: Path) -> dict[str, Any] | None:
    if not cache_path.exists():
        return None
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("rate_krw"):
            return data
    except Exception:
        return None
    return None


def _write_fx_cache(cache_path: Path, snapshot: dict[str, Any]) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = cache_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(cache_path)


def _attach_trend(
    snapshot: dict[str, Any],
    prev_day_rate_krw: float,
    avg_3m_rate_krw: float,
) -> dict[str, Any]:
    trend = compute_fx_trend_context(
        rate_krw=float(snapshot["rate_krw"]),
        prev_day_rate_krw=prev_day_rate_krw,
        avg_3m_rate_krw=avg_3m_rate_krw,
    )
    return {
        **snapshot,
        "prev_day_rate_krw": trend["prev_day_rate_krw"],
        "avg_3m_rate_krw": trend["avg_3m_rate_krw"],
        "history_days": trend["history_days"],
        "trend": trend,
    }


def get_daily_fx_rate(
    data_dir: Path | str = DEFAULT_DATA_DIR,
    now_kst: datetime | None = None,
    force_refresh: bool = False,
    offline: bool = False,
    simulated_rate: float | None = None,
    fallback_rate: float = 1470.0,
) -> dict[str, Any]:
    """Resolve the active USD/KRW rate under Daily 09:00 KST Lock with trend context and fallback."""
    effective_date, basis_note = determine_effective_business_date(now_kst)
    effective_str = effective_date.isoformat()
    fixed_at_str = f"{effective_str} 09:00 KST"

    cache_path = Path(data_dir) / "fx_cache.json"
    cached = _read_fx_cache(cache_path)
    base_prev = float((cached or {}).get("prev_day_rate_krw") or DEFAULT_PREV_DAY_RATE)
    base_avg_3m = float((cached or {}).get("avg_3m_rate_krw") or DEFAULT_AVG_3M_RATE)

    if simulated_rate is not None:
        return _attach_trend(
            {
                "rate_krw": round(float(simulated_rate), 2),
                "effective_date": effective_str,
                "fixed_at_kst": f"{effective_str} (시뮬레이션)",
                "basis_note": "시연용 환율 변동 시뮬레이션",
                "source": "사용자 시뮬레이션 입력",
                "status": "simulated",
                "warning": "",
            },
            prev_day_rate_krw=base_prev,
            avg_3m_rate_krw=base_avg_3m,
        )

    if (
        cached
        and not force_refresh
        and cached.get("effective_date") == effective_str
        and cached.get("prev_day_rate_krw") is not None
        and cached.get("avg_3m_rate_krw") is not None
    ):
        return _attach_trend(
            {
                "rate_krw": float(cached["rate_krw"]),
                "effective_date": effective_str,
                "fixed_at_kst": cached.get("fixed_at_kst", fixed_at_str),
                "basis_note": basis_note,
                "source": cached.get("source", "fx_cache.json"),
                "status": "cached",
                "warning": "",
            },
            prev_day_rate_krw=base_prev,
            avg_3m_rate_krw=base_avg_3m,
        )

    if not offline:
        try:
            live_rate, source_name = fetch_live_usdkrw()
            hist_prev, hist_avg_3m = None, None
            try:
                hist_prev, hist_avg_3m = fetch_historical_fx_stats()
            except Exception:
                hist_prev, hist_avg_3m = None, None

            resolved_prev = hist_prev if hist_prev is not None else base_prev
            resolved_avg = hist_avg_3m if hist_avg_3m is not None else base_avg_3m
            snapshot = {
                "rate_krw": live_rate,
                "effective_date": effective_str,
                "fixed_at_kst": fixed_at_str,
                "basis_note": basis_note,
                "source": source_name,
                "status": "live",
                "prev_day_rate_krw": resolved_prev,
                "avg_3m_rate_krw": resolved_avg,
                "history_days": 90,
            }
            _write_fx_cache(cache_path, snapshot)
            return _attach_trend(
                {**snapshot, "warning": ""},
                prev_day_rate_krw=resolved_prev,
                avg_3m_rate_krw=resolved_avg,
            )
        except Exception as exc:
            err_msg = str(exc)
    else:
        err_msg = "오프라인 모드 활성화"

    if cached and cached.get("rate_krw"):
        return _attach_trend(
            {
                "rate_krw": float(cached["rate_krw"]),
                "effective_date": cached.get("effective_date", effective_str),
                "fixed_at_kst": cached.get("fixed_at_kst", fixed_at_str),
                "basis_note": f"{basis_note} (직전 캐시 폴백)",
                "source": f"캐시 폴백 ({cached.get('source', 'fx_cache.json')})",
                "status": "fallback_cache",
                "warning": f"실시간 환율 조회 실패로 직전 확정 환율을 적용했습니다 ({err_msg}).",
            },
            prev_day_rate_krw=base_prev,
            avg_3m_rate_krw=base_avg_3m,
        )

    return _attach_trend(
        {
            "rate_krw": float(fallback_rate),
            "effective_date": effective_str,
            "fixed_at_kst": fixed_at_str,
            "basis_note": f"{basis_note} (기본 기준환율 폴백)",
            "source": "기본 기준환율 (settings.fallback_fx_rate)",
            "status": "fallback_default",
            "warning": f"환율 조회 및 캐시 확인에 실패하여 기본 환율({fallback_rate:,.0f}원)을 적용했습니다.",
        },
        prev_day_rate_krw=base_prev,
        avg_3m_rate_krw=base_avg_3m,
    )


def calculate_product_pricing(
    products: list[dict[str, Any]],
    fx_rate_krw: float,
    markup_pct: float = 20.0,
    baseline_fx_rate: float = 1470.0,
) -> list[dict[str, Any]]:
    """Compute unit cost, FX-linked price, baseline comparison, and margin % for all products."""
    rows: list[dict[str, Any]] = []
    for prod in products:
        cost_usd = prod.get("cost_usd")
        is_fx = cost_usd is not None
        if is_fx:
            unit_cost = round(float(cost_usd) * float(fx_rate_krw))
            applied_price = round(unit_cost * (1.0 + markup_pct / 100.0))
            baseline_cost = round(float(cost_usd) * float(baseline_fx_rate))
            baseline_price = round(baseline_cost * (1.0 + markup_pct / 100.0))
            price_diff = applied_price - baseline_price
            old_price_margin_pct = (
                round((baseline_price - unit_cost) / baseline_price * 100.0, 1)
                if baseline_price > 0
                else 0.0
            )
        else:
            unit_cost = int(prod.get("cost_krw") or 0)
            applied_price = int(prod.get("standard_price_krw") or 0)
            baseline_price = applied_price
            price_diff = 0
            old_price_margin_pct = (
                round((applied_price - unit_cost) / applied_price * 100.0, 1)
                if applied_price > 0
                else 0.0
            )

        margin_pct = (
            round((applied_price - unit_cost) / applied_price * 100.0, 1)
            if applied_price > 0
            else 0.0
        )

        rows.append(
            {
                "product_id": prod["product_id"],
                "name": prod["name"],
                "category": prod["category"],
                "unit": prod["unit"],
                "is_fx_linked": is_fx,
                "cost_usd": float(cost_usd) if is_fx else None,
                "unit_cost_krw": unit_cost,
                "applied_price_krw": applied_price,
                "baseline_price_krw": baseline_price,
                "price_diff_krw": price_diff,
                "margin_pct": margin_pct,
                "old_price_margin_pct": old_price_margin_pct,
            }
        )
    return rows
