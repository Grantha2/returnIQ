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


if __name__ == "__main__":
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    create_schema(connection)
    connection.close()
    print("Schema created.")
