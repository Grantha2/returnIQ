import sqlite3


def reset_canonical_tables(conn: sqlite3.Connection) -> None:
    c = conn.cursor()
    c.execute("DELETE FROM orders")
    c.execute("DELETE FROM order_items")
    c.execute("DELETE FROM returns")
    c.execute("DELETE FROM inspections")
    conn.commit()


def build_canonical(conn: sqlite3.Connection) -> None:
    c = conn.cursor()

    # Orders
    c.execute(
        """
        INSERT INTO orders (internal_order_id, customer_id, order_date, channel, revenue)
        SELECT
            m.internal_order_id,
            s.customer_id,
            s.order_date,
            s.channel,
            s.revenue
        FROM id_map_orders m
        JOIN raw_shopify_orders s
            ON m.shopify_order_id = s.shopify_order_id
        """
    )

    # Order items
    c.execute(
        """
        INSERT INTO order_items (internal_order_id, internal_sku, qty, unit_price, vendor, category)
        SELECT
            m.internal_order_id,
            sm.internal_sku,
            s.qty,
            s.unit_price,
            sm.vendor,
            sm.category
        FROM raw_shopify_orders s
        JOIN id_map_orders m
            ON s.shopify_order_id = m.shopify_order_id
        JOIN sku_map sm
            ON s.sku = sm.shopify_sku
        """
    )

    # Returns
    c.execute(
        """
        INSERT INTO returns (internal_return_id, internal_order_id, created_at, received_at, status, refund_amount)
        SELECT
            'RET_' || r.return_id,
            m.internal_order_id,
            r.created_at,
            r.received_at,
            r.status,
            r.refund_amount
        FROM raw_returns_platform r
        JOIN id_map_orders m
            ON r.order_ref = m.internal_order_id
        """
    )

    # Inspections
    c.execute(
        """
        INSERT INTO inspections (
            inspection_id,
            internal_return_id,
            internal_sku,
            grade,
            disposition,
            defect_code,
            reason_raw,
            reason_normalized,
            evidence_quality,
            inspector,
            inspected_at
        )
        SELECT
            w.inspection_id,
            'RET_' || m.returns_order_ref,
            sm.internal_sku,
            w.grade,
            w.disposition,
            w.defect_code,
            rp.reason_raw,
            rm.normalized_reason,
            CASE
                WHEN w.grade IN ('C', 'D', 'F') THEN 'confirmed_by_inspection'
                ELSE 'customer_claim_only'
            END,
            w.inspector,
            w.inspected_at
        FROM raw_wms_shipments w
        JOIN id_map_orders m
            ON w.wms_order_id = m.wms_order_id
        JOIN raw_returns_platform rp
            ON m.returns_order_ref = rp.return_id
        JOIN raw_shopify_orders so
            ON m.shopify_order_id = so.shopify_order_id
        JOIN sku_map sm
            ON so.sku = sm.shopify_sku
        LEFT JOIN reason_map rm
            ON rp.reason_raw = rm.raw_reason
        """
    )

    conn.commit()

