import sqlite3
from typing import Iterable, Optional

import pandas as pd

from config import DB_PATH


def get_conn() -> sqlite3.Connection:
    return sqlite3.connect(DB_PATH)


def load_df(query: str, params: Optional[Iterable] = None) -> pd.DataFrame:
    with sqlite3.connect(DB_PATH) as conn:
        return pd.read_sql_query(query, conn, params=params)


def vendor_options() -> list[str]:
    df = load_df("SELECT DISTINCT vendor FROM sku_map ORDER BY vendor")
    return df["vendor"].dropna().tolist()


def header_kpis() -> dict:
    orders = load_df("SELECT COUNT(*) as cnt FROM orders").iloc[0]["cnt"]
    returns = load_df("SELECT COUNT(*) as cnt FROM returns").iloc[0]["cnt"]
    return_rate = returns / orders if orders else 0

    cycle_q = """
        SELECT AVG(
            (julianday(i.inspected_at) - julianday(r.created_at))
        ) as avg_days
        FROM returns r
        JOIN inspections i ON r.internal_return_id = i.internal_return_id
    """
    cycle_time = load_df(cycle_q).iloc[0]["avg_days"] or 0

    coverage_q = """
        SELECT
            SUM(CASE WHEN match_confidence >= 0.9 THEN 1 ELSE 0 END) * 1.0 / COUNT(*) as pct
        FROM id_map_orders
    """
    coverage = load_df(coverage_q).iloc[0]["pct"] or 0

    return {
        "total_returns": int(returns),
        "total_orders": int(orders),
        "return_rate": round(return_rate * 100, 1),
        "avg_cycle_days": round(cycle_time, 1),
        "data_coverage_pct": round(coverage * 100, 1),
    }


def match_confidence() -> dict:
    """
    Compute join-completeness confidence from fact_returns view.

    Returns a dict with:
        confidence_pct  - % of returns with all 3 sources matched
        matched         - count of fully-matched returns
        total           - total returns in fact view
        per_source      - dict with pct for has_pos, has_accounting, has_inspection
    """
    q = """
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN has_pos = 1 AND has_accounting = 1 AND has_inspection = 1
                THEN 1 ELSE 0 END) AS matched,
            SUM(has_pos) * 100.0 / NULLIF(COUNT(*), 0) AS pct_pos,
            SUM(has_accounting) * 100.0 / NULLIF(COUNT(*), 0) AS pct_accounting,
            SUM(has_inspection) * 100.0 / NULLIF(COUNT(*), 0) AS pct_inspection
        FROM fact_returns
    """
    row = load_df(q).iloc[0]
    total = int(row["total"]) if row["total"] else 0
    matched = int(row["matched"]) if row["matched"] else 0
    confidence_pct = round(matched / total * 100, 1) if total else 0.0

    return {
        "confidence_pct": confidence_pct,
        "matched": matched,
        "total": total,
        "per_source": {
            "pos": round(float(row["pct_pos"] or 0), 1),
            "accounting": round(float(row["pct_accounting"] or 0), 1),
            "inspection": round(float(row["pct_inspection"] or 0), 1),
        },
    }


def weekly_return_rate() -> pd.DataFrame:
    q = """
        SELECT
            strftime('%Y-W%W', o.order_date) as week,
            COUNT(DISTINCT o.internal_order_id) as total_orders,
            COUNT(DISTINCT r.internal_order_id) as total_returns
        FROM orders o
        LEFT JOIN returns r ON o.internal_order_id = r.internal_order_id
        GROUP BY week
        ORDER BY week
    """
    df = load_df(q)
    df["return_rate"] = df["total_returns"] / df["total_orders"] * 100
    return df


def return_reasons_summary() -> pd.DataFrame:
    q = """
        SELECT
            reason_normalized,
            evidence_quality,
            COUNT(*) as count
        FROM inspections
        GROUP BY reason_normalized, evidence_quality
        ORDER BY count DESC
    """
    return load_df(q)


def claims_vs_confirmed() -> pd.DataFrame:
    q = """
        SELECT
            reason_normalized,
            SUM(CASE WHEN evidence_quality='customer_claim_only' THEN 1 ELSE 0 END) as claims,
            SUM(CASE WHEN evidence_quality='confirmed_by_inspection' THEN 1 ELSE 0 END) as confirmed
        FROM inspections
        GROUP BY reason_normalized
        ORDER BY (claims+confirmed) DESC
    """
    return load_df(q)


def cycle_time_stages() -> dict:
    q = """
        SELECT
            r.internal_return_id,
            r.created_at,
            r.received_at,
            i.inspected_at
        FROM returns r
        JOIN inspections i ON r.internal_return_id = i.internal_return_id
        WHERE r.received_at IS NOT NULL AND i.inspected_at IS NOT NULL
    """
    df = load_df(q)
    df["to_receive"] = (pd.to_datetime(df["received_at"]) - pd.to_datetime(df["created_at"])).dt.total_seconds() / 86400
    df["to_inspect"] = (pd.to_datetime(df["inspected_at"]) - pd.to_datetime(df["received_at"])).dt.total_seconds() / 86400
    df["total"] = df["to_receive"] + df["to_inspect"]

    return {
        "Created → Received": round(df["to_receive"].median(), 2),
        "Received → Inspected": round(df["to_inspect"].median(), 2),
        "Total Cycle": round(df["total"].median(), 2),
    }


def disposition_mix() -> pd.DataFrame:
    q = """
        SELECT
            i.disposition,
            COUNT(*) as count,
            SUM(r.refund_amount) as total_refund
        FROM inspections i
        JOIN returns r ON i.internal_return_id = r.internal_return_id
        GROUP BY i.disposition
    """
    return load_df(q)


def top_sku_loss(limit: int = 15) -> pd.DataFrame:
    q = """
        SELECT
            i.internal_sku,
            sm.product_name,
            sm.category,
            sm.vendor,
            COUNT(*) as return_count,
            AVG(CASE WHEN i.grade IN ('C','D','F') THEN 1.0 ELSE 0.0 END) * 100 as defect_rate,
            SUM(r.refund_amount) as total_loss
        FROM inspections i
        JOIN returns r ON i.internal_return_id = r.internal_return_id
        JOIN sku_map sm ON i.internal_sku = sm.internal_sku
        GROUP BY i.internal_sku
        ORDER BY total_loss DESC
        LIMIT ?
    """
    df = load_df(q, params=(limit,))
    df["defect_rate"] = df["defect_rate"].round(1)
    df["total_loss"] = df["total_loss"].round(0)
    return df


def vendor_defect_heatmap() -> pd.DataFrame:
    q = """
        SELECT
            sm.vendor,
            i.reason_normalized,
            COUNT(*) as count
        FROM inspections i
        JOIN sku_map sm ON i.internal_sku = sm.internal_sku
        WHERE i.grade IN ('C','D','F')
        GROUP BY sm.vendor, i.reason_normalized
    """
    df = load_df(q)
    if df.empty:
        return df
    pivot = df.pivot_table(index="vendor", columns="reason_normalized", values="count", fill_value=0)
    pivot["total"] = pivot.sum(axis=1)
    pivot = pivot.nlargest(15, "total").drop(columns="total")
    return pivot


def ops_metrics() -> dict:
    rework_q = """
        SELECT
            COUNT(DISTINCT internal_return_id) as reworked
        FROM (
            SELECT internal_return_id, COUNT(*) as cnt
            FROM inspections
            GROUP BY internal_return_id
            HAVING cnt > 1
        )
    """
    total_q = "SELECT COUNT(DISTINCT internal_return_id) as total FROM inspections"
    reworked = load_df(rework_q).iloc[0]["reworked"]
    total = load_df(total_q).iloc[0]["total"]
    rework_rate = (reworked / total * 100) if total else 0

    inspector_q = """
        SELECT
            inspector,
            COUNT(*) as inspections,
            AVG(CASE WHEN grade IN ('C','D','F') THEN 1.0 ELSE 0.0 END)*100 as defect_find_rate
        FROM inspections
        GROUP BY inspector
        ORDER BY inspections DESC
    """
    inspector_df = load_df(inspector_q)

    minutes_q = """
        WITH first_inspection AS (
            SELECT internal_return_id, MIN(inspected_at) AS first_inspected_at
            FROM inspections
            GROUP BY internal_return_id
        )
        SELECT AVG(
            ((julianday(fi.first_inspected_at) - julianday(r.created_at)) * 1440.0)
            / NULLIF(oi.qty, 0)
        ) AS minutes_per_unit
        FROM returns r
        JOIN first_inspection fi
            ON r.internal_return_id = fi.internal_return_id
        JOIN order_items oi
            ON r.internal_order_id = oi.internal_order_id
    """
    minutes_per_unit = load_df(minutes_q).iloc[0]["minutes_per_unit"] or 0

    return {
        "rework_rate": round(rework_rate, 1),
        "reworked_count": int(reworked),
        "total_inspected": int(total),
        "minutes_per_unit": round(minutes_per_unit, 1),
        "inspector_df": inspector_df,
    }


def get_filtered_returns(
    date_start=None,
    date_end=None,
    categories=None,
    vendors=None,
    channels=None,
    reasons=None,
) -> pd.DataFrame:
    conditions = []
    params: list = []

    if date_start:
        conditions.append("o.order_date >= ?")
        params.append(str(date_start))
    if date_end:
        conditions.append("o.order_date <= ?")
        params.append(str(date_end))
    if categories:
        placeholders = ",".join(["?"] * len(categories))
        conditions.append(f"oi.category IN ({placeholders})")
        params.extend(categories)
    if vendors:
        placeholders = ",".join(["?"] * len(vendors))
        conditions.append(f"oi.vendor IN ({placeholders})")
        params.extend(vendors)
    if channels:
        placeholders = ",".join(["?"] * len(channels))
        conditions.append(f"o.channel IN ({placeholders})")
        params.extend(channels)
    if reasons:
        placeholders = ",".join(["?"] * len(reasons))
        conditions.append(f"i.reason_normalized IN ({placeholders})")
        params.extend(reasons)

    where = "WHERE " + " AND ".join(conditions) if conditions else ""

    q = f"""
        SELECT
            r.internal_return_id,
            r.internal_order_id,
            r.created_at,
            r.received_at,
            r.status,
            r.refund_amount,
            o.order_date,
            o.channel,
            oi.category,
            oi.vendor,
            i.grade,
            i.disposition,
            i.reason_normalized,
            i.evidence_quality,
            i.internal_sku,
            i.inspected_at,
            sm.product_name
        FROM returns r
        JOIN orders o ON r.internal_order_id = o.internal_order_id
        LEFT JOIN order_items oi ON o.internal_order_id = oi.internal_order_id
        LEFT JOIN inspections i ON r.internal_return_id = i.internal_return_id
        LEFT JOIN sku_map sm ON i.internal_sku = sm.internal_sku
        {where}
    """
    return load_df(q, params=params if params else None)
