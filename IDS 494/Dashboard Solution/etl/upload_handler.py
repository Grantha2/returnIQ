"""
upload_handler.py
-----------------
Handles real CSV data uploads from SMB data sources:
  - Shopify orders export
  - Returns platform export (manual log or Loop/AfterShip)
  - Warehouse / WMS inspection export

Provides template DataFrames for download, column validation,
and a full rebuild pipeline that replaces demo data with live data.
"""

import sqlite3
import uuid

import pandas as pd

from config import DB_PATH
from etl.schema import create_schema

# ─────────────────────────────────────────────────────────────
# Expected column definitions per source
# ─────────────────────────────────────────────────────────────

SHOPIFY_COLS = {
    "order_id":    "Unique order identifier (e.g. #1001)",
    "order_date":  "Date order was placed (YYYY-MM-DD)",
    "channel":     "Sales channel: web, mobile, or marketplace",
    "sku":         "Product SKU code",
    "qty":         "Quantity ordered (integer)",
    "unit_price":  "Price per unit (number)",
    "customer_id": "Customer identifier (any unique string)",
}

RETURNS_COLS = {
    "return_id":      "Unique return identifier",
    "order_id":       "Matching order_id from Shopify export",
    "created_at":     "Date return was requested (YYYY-MM-DD)",
    "received_at":    "Date return was physically received (YYYY-MM-DD)",
    "status":         "Return status: open, processing, or closed",
    "refund_amount":  "Refund value issued (number)",
    "reason":         "Customer-stated return reason (free text)",
}

WMS_COLS = {
    "order_id":      "Matching order_id from Shopify export",
    "sku":           "Product SKU code",
    "grade":         "Inspection grade: A, B, C, D, or F",
    "disposition":   "Outcome: restock, refurbish, liquidate, or scrap",
    "inspected_at":  "Date of inspection (YYYY-MM-DD)",
    "inspector":     "Inspector name or ID (optional)",
}

_SOURCE_COLS = {
    "shopify": SHOPIFY_COLS,
    "returns": RETURNS_COLS,
    "wms":     WMS_COLS,
}

# ─────────────────────────────────────────────────────────────
# Template generation
# ─────────────────────────────────────────────────────────────

_SHOPIFY_EXAMPLE = {
    "order_id":    ["#1001", "#1002"],
    "order_date":  ["2024-07-15", "2024-07-16"],
    "channel":     ["web", "mobile"],
    "sku":         ["SKU-ABC", "SKU-DEF"],
    "qty":         [1, 2],
    "unit_price":  [49.99, 29.99],
    "customer_id": ["CUST-001", "CUST-002"],
}

_RETURNS_EXAMPLE = {
    "return_id":     ["RET-001", "RET-002"],
    "order_id":      ["#1001", "#1002"],
    "created_at":    ["2024-07-22", "2024-07-25"],
    "received_at":   ["2024-07-25", "2024-07-28"],
    "status":        ["closed", "processing"],
    "refund_amount": [49.99, 59.98],
    "reason":        ["wrong size", "defective product"],
}

_WMS_EXAMPLE = {
    "order_id":     ["#1001", "#1002"],
    "sku":          ["SKU-ABC", "SKU-DEF"],
    "grade":        ["B", "D"],
    "disposition":  ["restock", "liquidate"],
    "inspected_at": ["2024-07-26", "2024-07-29"],
    "inspector":    ["Jane S.", "Mark T."],
}

_EXAMPLES = {
    "shopify": _SHOPIFY_EXAMPLE,
    "returns": _RETURNS_EXAMPLE,
    "wms":     _WMS_EXAMPLE,
}


def get_template_df(source: str) -> pd.DataFrame:
    """Return a small example DataFrame with the correct columns for `source`."""
    return pd.DataFrame(_EXAMPLES[source])


# ─────────────────────────────────────────────────────────────
# Validation
# ─────────────────────────────────────────────────────────────

def validate_upload(df: pd.DataFrame, source: str) -> tuple[bool, list[str], list[str]]:
    """
    Validate that `df` has the required columns for `source`.

    Returns:
        (is_valid, missing_cols, warnings)
    """
    required = set(_SOURCE_COLS[source].keys())
    present = {c.strip().lower() for c in df.columns}
    missing = sorted(required - present)
    warnings = []

    if not missing and source == "wms":
        valid_grades = {"A", "B", "C", "D", "F"}
        bad_grades = set(df["grade"].dropna().unique()) - valid_grades
        if bad_grades:
            warnings.append(f"Unrecognized grades will be treated as 'A': {sorted(bad_grades)}")

    if not missing and source == "returns":
        valid_statuses = {"open", "processing", "closed"}
        bad_statuses = set(df["status"].dropna().str.lower().unique()) - valid_statuses
        if bad_statuses:
            warnings.append(f"Unrecognized statuses will be kept as-is: {sorted(bad_statuses)}")

    return (len(missing) == 0, missing, warnings)


# ─────────────────────────────────────────────────────────────
# Reason normalization (mirrors seed_mappings logic)
# ─────────────────────────────────────────────────────────────

_REASON_KEYWORDS = {
    "Fit":              ["size", "fit", "small", "big", "tight", "loose", "short", "long"],
    "Defect":           ["defect", "broken", "damage", "crack", "fault", "malfunction", "stopped working"],
    "Not as described": ["expected", "described", "different", "color", "look", "photo", "listing"],
    "Changed mind":     ["changed", "mind", "no longer", "mistake", "order by mistake", "gifting"],
    "Shipping damage":  ["shipping", "transit", "crushed", "package", "arrived broken"],
}


def _normalize_reason(raw: str) -> str:
    if not raw or not isinstance(raw, str):
        return "Other"
    low = raw.lower()
    for normalized, keywords in _REASON_KEYWORDS.items():
        if any(kw in low for kw in keywords):
            return normalized
    return "Other"


# ─────────────────────────────────────────────────────────────
# Full rebuild from uploaded DataFrames
# ─────────────────────────────────────────────────────────────

def _short_id(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:8].upper()


def rebuild_from_uploads(
    conn: sqlite3.Connection,
    shopify_df: pd.DataFrame,
    returns_df: pd.DataFrame,
    wms_df: pd.DataFrame,
) -> dict:
    """
    Clear existing data and rebuild canonical tables from uploaded CSVs.

    Returns a summary dict with row counts for the UI status display.
    """
    # Normalize column names to lowercase/stripped
    shopify_df.columns = [c.strip().lower() for c in shopify_df.columns]
    returns_df.columns = [c.strip().lower() for c in returns_df.columns]
    wms_df.columns = [c.strip().lower() for c in wms_df.columns]

    c = conn.cursor()

    # Clear all tables
    for table in [
        "raw_shopify_orders", "raw_returns_platform", "raw_wms_shipments",
        "id_map_orders", "sku_map", "reason_map",
        "orders", "order_items", "returns", "inspections",
    ]:
        c.execute(f"DELETE FROM {table}")

    # ── Build SKU map from unique SKUs across Shopify + WMS ──────────────
    all_skus = pd.concat([
        shopify_df[["sku"]].rename(columns={"sku": "shopify_sku"}),
        wms_df[["sku"]].rename(columns={"sku": "shopify_sku"}),
    ]).drop_duplicates("shopify_sku").dropna()

    sku_lookup: dict[str, str] = {}  # shopify_sku → internal_sku
    for _, row in all_skus.iterrows():
        internal_sku = _short_id("INT-")
        sku_lookup[row["shopify_sku"]] = internal_sku
        c.execute(
            "INSERT OR REPLACE INTO sku_map (internal_sku, shopify_sku, wms_sku, product_name, category, vendor) VALUES (?,?,?,?,?,?)",
            (internal_sku, row["shopify_sku"], row["shopify_sku"], row["shopify_sku"], "Uncategorized", "Unknown"),
        )

    # ── Reason map ───────────────────────────────────────────────────────
    if "reason" in returns_df.columns:
        for raw_reason in returns_df["reason"].dropna().unique():
            normalized = _normalize_reason(raw_reason)
            c.execute(
                "INSERT OR REPLACE INTO reason_map (raw_reason, normalized_reason) VALUES (?,?)",
                (raw_reason, normalized),
            )

    # ── Order ID mapping: user order_id → internal ───────────────────────
    order_id_lookup: dict[str, str] = {}  # user order_id → internal_order_id
    for user_order_id in shopify_df["order_id"].dropna().unique():
        internal_order_id = _short_id("ORD-")
        order_id_lookup[user_order_id] = internal_order_id

    # ── Raw Shopify orders + canonical orders/order_items ─────────────────
    shopify_df["order_date"] = pd.to_datetime(shopify_df["order_date"], errors="coerce").dt.strftime("%Y-%m-%d")
    shopify_df["qty"] = pd.to_numeric(shopify_df["qty"], errors="coerce").fillna(1).astype(int)
    shopify_df["unit_price"] = pd.to_numeric(shopify_df["unit_price"], errors="coerce").fillna(0)
    shopify_df["revenue"] = shopify_df["unit_price"] * shopify_df["qty"]
    shopify_df["channel"] = shopify_df.get("channel", pd.Series(["web"] * len(shopify_df)))
    shopify_df["customer_id"] = shopify_df.get("customer_id", shopify_df["order_id"])

    for _, row in shopify_df.iterrows():
        user_oid = str(row["order_id"])
        internal_oid = order_id_lookup.get(user_oid, _short_id("ORD-"))
        shopify_oid = _short_id("SH-")
        internal_sku = sku_lookup.get(str(row["sku"]), _short_id("INT-"))

        c.execute(
            "INSERT OR REPLACE INTO raw_shopify_orders VALUES (?,?,?,?,?,?,?,?)",
            (shopify_oid, str(row.get("customer_id", "")), row["order_date"],
             str(row.get("channel", "web")), str(row["sku"]),
             int(row["qty"]), float(row["unit_price"]), float(row["revenue"])),
        )
        c.execute(
            "INSERT OR REPLACE INTO orders VALUES (?,?,?,?,?)",
            (internal_oid, str(row.get("customer_id", "")), row["order_date"],
             str(row.get("channel", "web")), float(row["revenue"])),
        )
        c.execute(
            "INSERT INTO order_items (internal_order_id, internal_sku, qty, unit_price, vendor, category) VALUES (?,?,?,?,?,?)",
            (internal_oid, internal_sku, int(row["qty"]), float(row["unit_price"]), "Unknown", "Uncategorized"),
        )
        c.execute(
            "INSERT OR REPLACE INTO id_map_orders VALUES (?,?,?,?,?)",
            (internal_oid, shopify_oid, None, None, 1.0),
        )

    # ── Raw returns + canonical returns ──────────────────────────────────
    returns_df["created_at"] = pd.to_datetime(returns_df["created_at"], errors="coerce").dt.strftime("%Y-%m-%d")
    returns_df["received_at"] = pd.to_datetime(returns_df["received_at"], errors="coerce").dt.strftime("%Y-%m-%d")
    returns_df["refund_amount"] = pd.to_numeric(returns_df["refund_amount"], errors="coerce").fillna(0)

    return_id_lookup: dict[str, str] = {}  # user return_id → internal_return_id
    for _, row in returns_df.iterrows():
        user_ret_id = str(row["return_id"])
        user_order_id = str(row["order_id"])
        internal_order_id = order_id_lookup.get(user_order_id)
        if internal_order_id is None:
            continue  # skip orphaned returns

        internal_return_id = _short_id("RET-")
        return_id_lookup[user_ret_id] = internal_return_id
        raw_reason = str(row.get("reason", ""))
        status = str(row.get("status", "closed")).lower()

        c.execute(
            "INSERT OR REPLACE INTO raw_returns_platform VALUES (?,?,?,?,?,?,?)",
            (user_ret_id, user_order_id, row["created_at"], row["received_at"],
             status, float(row["refund_amount"]), raw_reason),
        )
        c.execute(
            "INSERT OR REPLACE INTO returns VALUES (?,?,?,?,?,?)",
            (internal_return_id, internal_order_id, row["created_at"], row["received_at"],
             status, float(row["refund_amount"])),
        )
        # Link return to order in id_map
        c.execute(
            "UPDATE id_map_orders SET returns_order_ref = ? WHERE internal_order_id = ?",
            (user_ret_id, internal_order_id),
        )

    # ── Raw WMS + canonical inspections ───────────────────────────────────
    wms_df["inspected_at"] = pd.to_datetime(wms_df["inspected_at"], errors="coerce").dt.strftime("%Y-%m-%d")
    valid_grades = {"A", "B", "C", "D", "F"}

    for _, row in wms_df.iterrows():
        user_order_id = str(row["order_id"])
        internal_order_id = order_id_lookup.get(user_order_id)
        if internal_order_id is None:
            continue

        # Find the return for this order
        internal_return_id = None
        ret = c.execute(
            "SELECT internal_return_id FROM returns WHERE internal_order_id = ? LIMIT 1",
            (internal_order_id,),
        ).fetchone()
        if ret:
            internal_return_id = ret[0]

        if internal_return_id is None:
            continue

        grade = str(row.get("grade", "A")).strip().upper()
        if grade not in valid_grades:
            grade = "A"

        internal_sku = sku_lookup.get(str(row["sku"]), _short_id("INT-"))
        disposition = str(row.get("disposition", "restock")).lower()
        inspector = str(row.get("inspector", "Unknown"))
        inspected_at = row["inspected_at"]

        # Look up normalized reason via return's raw reason
        raw_reason_row = c.execute(
            "SELECT reason_raw FROM raw_returns_platform WHERE return_id IN "
            "(SELECT returns_order_ref FROM id_map_orders WHERE internal_order_id = ?) LIMIT 1",
            (internal_order_id,),
        ).fetchone()
        raw_reason = raw_reason_row[0] if raw_reason_row else ""
        reason_normalized = _normalize_reason(raw_reason)

        evidence_quality = (
            "confirmed_by_inspection" if grade in ("C", "D", "F")
            else "customer_claim_only"
        )

        wms_oid = _short_id("WMS-")
        insp_id = _short_id("INS-")

        c.execute(
            "INSERT OR REPLACE INTO raw_wms_shipments VALUES (?,?,?,?,?,?,?,?,?)",
            (wms_oid, user_order_id, insp_id, str(row["sku"]),
             grade, disposition, None, inspected_at, inspector),
        )
        c.execute(
            "INSERT OR REPLACE INTO inspections VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (insp_id, internal_return_id, internal_sku, grade, disposition,
             None, raw_reason, reason_normalized, evidence_quality,
             inspector, inspected_at),
        )
        # Update id_map with wms ref
        c.execute(
            "UPDATE id_map_orders SET wms_order_id = ? WHERE internal_order_id = ?",
            (wms_oid, internal_order_id),
        )

    conn.commit()

    summary = {
        "orders": len(shopify_df),
        "returns": len(returns_df),
        "inspections": len(wms_df),
    }
    return summary
