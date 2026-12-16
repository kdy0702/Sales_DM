"""JSON DB loader, derived customer metrics calculator, and DM log persistence."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
KST = timezone(timedelta(hours=9))


def _read_json(path: Path, default: Any) -> Any:
    """Read UTF-8 JSON file or return default when missing."""
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as fp:
        return json.load(fp)


def _write_json(path: Path, payload: Any) -> None:
    """Write UTF-8 JSON atomically via temp file replacement."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as fp:
        json.dump(payload, fp, ensure_ascii=False, indent=2)
    tmp_path.replace(path)


def load_all_data(data_dir: Path | str = DEFAULT_DATA_DIR) -> dict[str, Any]:
    """Load all JSON DB tables and compute deterministic customer and invoice metrics."""
    base = Path(data_dir)
    raw_customers: list[dict[str, Any]] = _read_json(base / "customers.json", [])
    products: list[dict[str, Any]] = _read_json(base / "products.json", [])
    sales: list[dict[str, Any]] = _read_json(base / "sales.json", [])
    tpl_cfg: dict[str, Any] = _read_json(base / "templates_settings.json", {})
    dm_logs: list[dict[str, Any]] = _read_json(base / "dm_logs.json", [])

    templates: list[dict[str, Any]] = list(tpl_cfg.get("templates") or [])
    settings: dict[str, Any] = dict(tpl_cfg.get("settings") or {})
    sales_reps: list[dict[str, Any]] = list(tpl_cfg.get("sales_reps") or [])

    rep_map = {rep["rep_id"]: rep for rep in sales_reps if rep.get("rep_id")}
    product_map = {prod["product_id"]: prod for prod in products if prod.get("product_id")}
    customer_name_map = {c["customer_id"]: c["name"] for c in raw_customers if c.get("customer_id")}

    sales_by_customer: dict[str, list[dict[str, Any]]] = {}
    enriched_sales: list[dict[str, Any]] = []
    for s in sales:
        cid = s.get("customer_id", "")
        pid = s.get("product_id", "")
        rid = s.get("rep_id", "")
        row = dict(s)
        row["customer_name"] = customer_name_map.get(cid, cid)
        row["product_name"] = product_map.get(pid, {}).get("name", pid)
        row["rep_name"] = rep_map.get(rid, {}).get("name", rid)
        enriched_sales.append(row)
        sales_by_customer.setdefault(cid, []).append(row)

    last_dm_by_customer: dict[str, str] = {}
    for log in dm_logs:
        if log.get("status") == "발송완료":
            cid = log.get("customer_id", "")
            sent_at = str(log.get("timestamp_kst") or "")
            if cid and sent_at > last_dm_by_customer.get(cid, ""):
                last_dm_by_customer[cid] = sent_at

    enriched_customers: list[dict[str, Any]] = []
    for raw_c in raw_customers:
        c = dict(raw_c)
        cid = c["customer_id"]
        cust_sales = sorted(
            sales_by_customer.get(cid, []),
            key=lambda item: item.get("trade_date", ""),
            reverse=True,
        )
        total_sales = sum(int(item.get("revenue") or 0) for item in cust_sales)
        last_sale_date = cust_sales[0]["trade_date"] if cust_sales else ""
        rep = rep_map.get(c.get("rep_id", ""), {})

        c["total_sales"] = total_sales
        c["sale_count"] = len(cust_sales)
        c["last_sale_date"] = last_sale_date
        c["last_dm_date"] = last_dm_by_customer.get(cid, "")
        c["customer_type"] = "매출 고객" if total_sales > 0 else "비매출 고객"
        c["dm_type"] = "맞춤 DM" if total_sales > 0 else "표준 제안서 DM"
        c["rep_name"] = rep.get("name", c.get("rep_id", ""))
        c["rep_email"] = rep.get("email", "")
        c["recent_sales"] = cust_sales
        c["unissued_tax_count"] = sum(
            1 for item in cust_sales if not bool(item.get("tax_invoice_issued"))
        )
        c["unpaid_count"] = sum(
            1 for item in cust_sales if not bool(item.get("payment_confirmed"))
        )
        enriched_customers.append(c)

    unissued_tax_sales = [s for s in enriched_sales if not bool(s.get("tax_invoice_issued"))]
    unpaid_sales = [s for s in enriched_sales if not bool(s.get("payment_confirmed"))]
    total_revenue = sum(int(s.get("revenue") or 0) for s in enriched_sales)

    return {
        "customers": enriched_customers,
        "customer_map": {c["customer_id"]: c for c in enriched_customers},
        "products": products,
        "product_map": product_map,
        "sales": sorted(enriched_sales, key=lambda item: item.get("trade_date", ""), reverse=True),
        "templates": templates,
        "settings": settings,
        "sales_reps": sales_reps,
        "rep_map": rep_map,
        "dm_logs": dm_logs,
        "summary": {
            "total_customers": len(enriched_customers),
            "total_revenue": total_revenue,
            "unissued_tax_sales": unissued_tax_sales,
            "unpaid_sales": unpaid_sales,
        },
    }


def append_dm_log(
    entry: dict[str, Any],
    data_dir: Path | str = DEFAULT_DATA_DIR,
) -> list[dict[str, Any]]:
    """Append a DM send/block log entry to dm_logs.json and return updated logs."""
    log_path = Path(data_dir) / "dm_logs.json"
    logs: list[dict[str, Any]] = _read_json(log_path, [])
    logs.append(entry)
    try:
        _write_json(log_path, logs)
    except OSError:
        # Read-only or ephemeral deployments still receive the updated in-memory list.
        pass
    return logs


def get_today_sent_count(
    dm_logs: list[dict[str, Any]],
    reference_date: date | None = None,
) -> int:
    """Count DM records marked '발송완료' on the reference KST date."""
    target_str = (reference_date or datetime.now(KST).date()).isoformat()
    count = 0
    for log in dm_logs:
        if log.get("status") != "발송완료":
            continue
        ts = str(log.get("timestamp_kst") or "")
        if ts.startswith(target_str):
            count += 1
    return count
