import os
import sqlite3

from config import DB_PATH


def create_schema(conn: sqlite3.Connection) -> None:
    c = conn.cursor()

    # --- Staging tables ---
    c.execute(
        """
    CREATE TABLE IF NOT EXISTS raw_shopify_orders (
        shopify_order_id TEXT PRIMARY KEY,
        customer_id TEXT,
        order_date TEXT,
        channel TEXT,
        sku TEXT,
        qty INTEGER,
        unit_price REAL,
        revenue REAL
    )"""
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS raw_returns_platform (
        return_id TEXT PRIMARY KEY,
        order_ref TEXT,
        created_at TEXT,
        received_at TEXT,
        status TEXT,
        refund_amount REAL,
        reason_raw TEXT
    )"""
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS raw_wms_shipments (
        wms_order_id TEXT PRIMARY KEY,
        shopify_ref TEXT,
        inspection_id TEXT,
        sku TEXT,
        grade TEXT,
        disposition TEXT,
        defect_code TEXT,
        inspected_at TEXT,
        inspector TEXT
    )"""
    )

    # --- Mapping tables ---
    c.execute(
        """
    CREATE TABLE IF NOT EXISTS id_map_orders (
        internal_order_id TEXT PRIMARY KEY,
        shopify_order_id TEXT,
        returns_order_ref TEXT,
        wms_order_id TEXT,
        match_confidence REAL
    )"""
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS sku_map (
        internal_sku TEXT PRIMARY KEY,
        shopify_sku TEXT,
        wms_sku TEXT,
        product_name TEXT,
        category TEXT,
        vendor TEXT
    )"""
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS reason_map (
        raw_reason TEXT PRIMARY KEY,
        normalized_reason TEXT
    )"""
    )

    # --- Canonical tables ---
    c.execute(
        """
    CREATE TABLE IF NOT EXISTS orders (
        internal_order_id TEXT PRIMARY KEY,
        customer_id TEXT,
        order_date TEXT,
        channel TEXT,
        revenue REAL
    )"""
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS order_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        internal_order_id TEXT,
        internal_sku TEXT,
        qty INTEGER,
        unit_price REAL,
        vendor TEXT,
        category TEXT
    )"""
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS returns (
        internal_return_id TEXT PRIMARY KEY,
        internal_order_id TEXT,
        created_at TEXT,
        received_at TEXT,
        status TEXT,
        refund_amount REAL
    )"""
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS inspections (
        inspection_id TEXT PRIMARY KEY,
        internal_return_id TEXT,
        internal_sku TEXT,
        grade TEXT,
        disposition TEXT,
        defect_code TEXT,
        reason_raw TEXT,
        reason_normalized TEXT,
        evidence_quality TEXT,
        inspector TEXT,
        inspected_at TEXT
    )"""
    )

    conn.commit()


def ensure_views(conn: sqlite3.Connection) -> None:
    """Create or refresh SQL views. Safe to call every startup (idempotent)."""
    c = conn.cursor()

    # Drop all managed views so definitions can be updated
    for view in [
        "fact_returns",
        "v_return_rate_by_sku",
        "v_claims_vs_confirmed",
        "v_cycle_time_buckets",
        "v_disposition_mix",
    ]:
        c.execute(f"DROP VIEW IF EXISTS {view}")

    # --- Unified fact view ---
    c.execute(
        """
    CREATE VIEW fact_returns AS
    SELECT
        r.internal_return_id   AS return_id,
        r.internal_order_id    AS order_id,
        i.internal_sku         AS sku,
        oi.qty,
        o.channel,
        i.reason_raw,
        i.reason_normalized    AS reason_norm,
        r.created_at           AS created_ts,
        i.inspected_at         AS inspected_ts,
        CASE WHEN r.status = 'closed' THEN r.received_at END AS closed_ts,
        i.disposition,
        i.grade,
        i.evidence_quality,
        r.refund_amount,
        oi.vendor,
        oi.category,
        sm.product_name,
        CASE WHEN o.internal_order_id IS NOT NULL THEN 1 ELSE 0 END AS has_pos,
        CASE WHEN r.internal_return_id IS NOT NULL THEN 1 ELSE 0 END AS has_accounting,
        CASE WHEN i.inspection_id IS NOT NULL THEN 1 ELSE 0 END AS has_inspection
    FROM returns r
    LEFT JOIN orders o
        ON r.internal_order_id = o.internal_order_id
    LEFT JOIN inspections i
        ON r.internal_return_id = i.internal_return_id
    LEFT JOIN order_items oi
        ON o.internal_order_id = oi.internal_order_id
        AND (i.internal_sku IS NULL OR oi.internal_sku = i.internal_sku)
    LEFT JOIN sku_map sm
        ON COALESCE(i.internal_sku, oi.internal_sku) = sm.internal_sku
    """
    )

    # --- Return rate per SKU ---
    c.execute(
        """
    CREATE VIEW v_return_rate_by_sku AS
    SELECT
        sm.internal_sku,
        sm.product_name,
        sm.category,
        sm.vendor,
        COUNT(DISTINCT oi.internal_order_id) AS total_orders,
        COUNT(DISTINCT r.internal_return_id) AS total_returns,
        ROUND(
            COUNT(DISTINCT r.internal_return_id) * 100.0
            / NULLIF(COUNT(DISTINCT oi.internal_order_id), 0),
            1
        ) AS return_rate_pct
    FROM sku_map sm
    JOIN order_items oi ON sm.internal_sku = oi.internal_sku
    LEFT JOIN returns r ON oi.internal_order_id = r.internal_order_id
    GROUP BY sm.internal_sku
    """
    )

    # --- Claims vs confirmed defects ---
    c.execute(
        """
    CREATE VIEW v_claims_vs_confirmed AS
    SELECT
        reason_normalized,
        SUM(CASE WHEN evidence_quality = 'customer_claim_only' THEN 1 ELSE 0 END) AS claims,
        SUM(CASE WHEN evidence_quality = 'confirmed_by_inspection' THEN 1 ELSE 0 END) AS confirmed,
        COUNT(*) AS total
    FROM inspections
    GROUP BY reason_normalized
    """
    )

    # --- Cycle time buckets ---
    c.execute(
        """
    CREATE VIEW v_cycle_time_buckets AS
    SELECT
        CASE
            WHEN days <= 2 THEN '0-2d'
            WHEN days <= 5 THEN '3-5d'
            WHEN days <= 10 THEN '6-10d'
            ELSE '10d+'
        END AS bucket,
        COUNT(*) AS count
    FROM (
        SELECT
            julianday(i.inspected_at) - julianday(r.created_at) AS days
        FROM returns r
        JOIN inspections i ON r.internal_return_id = i.internal_return_id
        WHERE i.inspected_at IS NOT NULL AND r.created_at IS NOT NULL
    )
    GROUP BY bucket
    """
    )

    # --- Disposition mix ---
    c.execute(
        """
    CREATE VIEW v_disposition_mix AS
    SELECT
        i.disposition,
        COUNT(*) AS count,
        SUM(r.refund_amount) AS total_refund,
        ROUND(AVG(r.refund_amount), 2) AS avg_refund
    FROM inspections i
    JOIN returns r ON i.internal_return_id = r.internal_return_id
    GROUP BY i.disposition
    """
    )

    conn.commit()


if __name__ == "__main__":
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    create_schema(connection)
    connection.close()
    print("Schema created.")
