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


def get_daily_fx_rate(
    data_dir: Path | str = DEFAULT_DATA_DIR,
    now_kst: datetime | None = None,
    force_refresh: bool = False,
    offline: bool = False,
    simulated_rate: float | None = None,
    fallback_rate: float = 1470.0,
) -> dict[str, Any]:
    """Resolve the active USD/KRW rate under Daily 09:00 KST Lock with graceful fallback."""
    effective_date, basis_note = determine_effective_business_date(now_kst)
    effective_str = effective_date.isoformat()
    fixed_at_str = f"{effective_str} 09:00 KST"

    if simulated_rate is not None:
        return {
            "rate_krw": round(float(simulated_rate), 2),
            "effective_date": effective_str,
            "fixed_at_kst": f"{effective_str} (시뮬레이션)",
            "basis_note": "시연용 환율 변동 시뮬레이션",
            "source": "사용자 시뮬레이션 입력",
            "status": "simulated",
            "warning": "",
        }

    cache_path = Path(data_dir) / "fx_cache.json"
    cached = _read_fx_cache(cache_path)

    if cached and not force_refresh and cached.get("effective_date") == effective_str:
        return {
            "rate_krw": float(cached["rate_krw"]),
            "effective_date": effective_str,
            "fixed_at_kst": cached.get("fixed_at_kst", fixed_at_str),
            "basis_note": basis_note,
            "source": cached.get("source", "fx_cache.json"),
            "status": "cached",
            "warning": "",
        }

    if not offline:
        try:
            live_rate, source_name = fetch_live_usdkrw()
            snapshot = {
                "rate_krw": live_rate,
                "effective_date": effective_str,
                "fixed_at_kst": fixed_at_str,
                "basis_note": basis_note,
                "source": source_name,
                "status": "live",
            }
            _write_fx_cache(cache_path, snapshot)
            return {**snapshot, "warning": ""}
        except Exception as exc:
            err_msg = str(exc)
    else:
        err_msg = "오프라인 모드 활성화"

    if cached and cached.get("rate_krw"):
        return {
            "rate_krw": float(cached["rate_krw"]),
            "effective_date": cached.get("effective_date", effective_str),
            "fixed_at_kst": cached.get("fixed_at_kst", fixed_at_str),
            "basis_note": f"{basis_note} (직전 캐시 폴백)",
            "source": f"캐시 폴백 ({cached.get('source', 'fx_cache.json')})",
            "status": "fallback_cache",
            "warning": f"실시간 환율 조회 실패로 직전 확정 환율을 적용했습니다 ({err_msg}).",
        }

    return {
        "rate_krw": float(fallback_rate),
        "effective_date": effective_str,
        "fixed_at_kst": fixed_at_str,
        "basis_note": f"{basis_note} (기본 기준환율 폴백)",
        "source": "기본 기준환율 (settings.fallback_fx_rate)",
        "status": "fallback_default",
        "warning": f"환율 조회 및 캐시 확인에 실패하여 기본 환율({fallback_rate:,.0f}원)을 적용했습니다.",
    }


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
