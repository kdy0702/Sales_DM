"""Unit tests for src/fx_engine.py Daily 09:00 KST FX Lock, fallback, and pricing."""

from __future__ import annotations

import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from src.db import DEFAULT_DATA_DIR, load_all_data
from src.fx_engine import (
    calculate_product_pricing,
    determine_effective_business_date,
    get_daily_fx_rate,
)

KST = timezone(timedelta(hours=9))


def test_determine_effective_business_date_rules() -> None:
    # Weekday >= 09:00 KST -> same day
    eff, note = determine_effective_business_date(datetime(2026, 12, 16, 9, 30, tzinfo=KST))
    assert eff == date(2026, 12, 16)
    assert "09:00 KST" in note

    # Weekday < 09:00 KST -> previous business day
    eff_early, note_early = determine_effective_business_date(datetime(2026, 12, 16, 8, 45, tzinfo=KST))
    assert eff_early == date(2026, 12, 15)
    assert "09:00 이전" in note_early

    # Monday < 09:00 KST -> Friday
    eff_mon_early, _ = determine_effective_business_date(datetime(2026, 12, 14, 8, 0, tzinfo=KST))
    assert eff_mon_early == date(2026, 12, 11)

    # Sunday -> Friday
    eff_sun, note_wknd = determine_effective_business_date(datetime(2026, 12, 13, 14, 0, tzinfo=KST))
    assert eff_sun == date(2026, 12, 11)
    assert "주말/공휴일" in note_wknd

    # Korean public holiday (Christmas 2026-12-25 Friday) -> Thursday 2026-12-24
    eff_xmas, _ = determine_effective_business_date(datetime(2026, 12, 25, 11, 0, tzinfo=KST))
    assert eff_xmas == date(2026, 12, 24)


def test_get_daily_fx_rate_cache_simulation_and_fallback(tmp_path: Path) -> None:
    tmp_data = tmp_path / "data"
    shutil.copytree(DEFAULT_DATA_DIR, tmp_data)

    # Same-day cache hit
    cached_res = get_daily_fx_rate(
        data_dir=tmp_data,
        now_kst=datetime(2026, 12, 16, 10, 0, tzinfo=KST),
        offline=True,
    )
    assert cached_res["status"] == "cached"
    assert cached_res["rate_krw"] == 1470.0

    # Simulation override
    sim_res = get_daily_fx_rate(
        data_dir=tmp_data,
        now_kst=datetime(2026, 12, 16, 10, 0, tzinfo=KST),
        simulated_rate=1550.0,
    )
    assert sim_res["status"] == "simulated"
    assert sim_res["rate_krw"] == 1550.0

    # Different effective date + offline -> fallback to cache
    fb_cache = get_daily_fx_rate(
        data_dir=tmp_data,
        now_kst=datetime(2026, 12, 17, 10, 0, tzinfo=KST),
        offline=True,
    )
    assert fb_cache["status"] == "fallback_cache"
    assert fb_cache["rate_krw"] == 1470.0
    assert fb_cache["warning"]

    # Missing cache + offline -> fallback default
    empty_dir = tmp_path / "empty_data"
    empty_dir.mkdir()
    fb_def = get_daily_fx_rate(
        data_dir=empty_dir,
        now_kst=datetime(2026, 12, 17, 10, 0, tzinfo=KST),
        offline=True,
        fallback_rate=1480.0,
    )
    assert fb_def["status"] == "fallback_default"
    assert fb_def["rate_krw"] == 1480.0


def test_calculate_product_pricing_and_margin_defense() -> None:
    products = load_all_data(DEFAULT_DATA_DIR)["products"]

    rows_1470 = calculate_product_pricing(products, fx_rate_krw=1470.0, markup_pct=20.0, baseline_fx_rate=1470.0)
    p03_base = next(r for r in rows_1470 if r["product_id"] == "P03")
    assert p03_base["unit_cost_krw"] == 176400
    assert p03_base["applied_price_krw"] == 211680
    assert p03_base["margin_pct"] == 16.7

    rows_1550 = calculate_product_pricing(products, fx_rate_krw=1550.0, markup_pct=20.0, baseline_fx_rate=1470.0)
    fx_rows = [r for r in rows_1550 if r["is_fx_linked"]]
    assert [r["product_id"] for r in fx_rows] == ["P03", "P06", "P07"]

    p03_high = next(r for r in rows_1550 if r["product_id"] == "P03")
    assert p03_high["unit_cost_krw"] == 186000
    assert p03_high["applied_price_krw"] == 223200
    assert p03_high["price_diff_krw"] == 11520
    assert p03_high["margin_pct"] == 16.7
    assert p03_high["old_price_margin_pct"] < p03_high["margin_pct"]

    p06_high = next(r for r in rows_1550 if r["product_id"] == "P06")
    assert p06_high["unit_cost_krw"] == 387500
    assert p06_high["applied_price_krw"] == 465000

    p07_high = next(r for r in rows_1550 if r["product_id"] == "P07")
    assert p07_high["unit_cost_krw"] == 279000
    assert p07_high["applied_price_krw"] == 334800
