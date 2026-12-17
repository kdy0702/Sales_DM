"""Unit tests for src/db.py JSON DB loader and DM log persistence."""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

from src.db import DEFAULT_DATA_DIR, append_dm_log, get_today_sent_count, load_all_data


def test_load_all_data_computes_customer_types_and_sales() -> None:
    db = load_all_data(DEFAULT_DATA_DIR)
    assert db["summary"]["total_customers"] == 10
    assert len(db["products"]) == 7
    assert len(db["templates"]) == 4
    assert len(db["sales"]) == 12

    c01 = db["customer_map"]["C01"]
    assert c01["customer_type"] == "매출 고객"
    assert c01["dm_type"] == "맞춤 DM"
    assert c01["total_sales"] == 4760000
    assert c01["last_sale_date"] == "2026-12-05"
    assert c01["rep_name"] == "김영업"

    c06 = db["customer_map"]["C06"]
    assert c06["customer_type"] == "비매출 고객"
    assert c06["dm_type"] == "표준 제안서 DM"
    assert c06["total_sales"] == 0

    c09 = db["customer_map"]["C09"]
    assert c09["customer_type"] == "매출 고객"
    assert c09["last_sale_date"] == "2026-04-15"

    top_customers = db["summary"]["top_customers"]
    assert len(top_customers) >= 5
    assert top_customers[0]["customer_id"] == "C02"
    assert top_customers[0]["total_sales"] >= top_customers[1]["total_sales"]


def test_append_dm_log_and_today_count_isolated(tmp_path: Path) -> None:
    tmp_data = tmp_path / "data"
    shutil.copytree(DEFAULT_DATA_DIR, tmp_data)

    updated = append_dm_log(
        {"timestamp_kst": "2026-12-16 10:15:00", "customer_id": "C01", "status": "발송완료"},
        data_dir=tmp_data,
    )
    updated = append_dm_log(
        {"timestamp_kst": "2026-12-16 10:20:00", "customer_id": "C07", "status": "발송차단"},
        data_dir=tmp_data,
    )
    assert len(updated) == 2
    assert get_today_sent_count(updated, reference_date=date(2026, 12, 16)) == 1
    assert get_today_sent_count(updated, reference_date=date(2026, 12, 17)) == 0
