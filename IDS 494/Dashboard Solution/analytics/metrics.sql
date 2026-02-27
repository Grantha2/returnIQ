-- =============================================================
-- ReturnIQ Analytics SQL Views
-- =============================================================
-- These views are registered in etl/schema.py ensure_views()
-- and can also be run standalone:
--   sqlite3 data/returniq.db < analytics/metrics.sql
-- =============================================================

-- Unified fact view: one row per return with join-completeness flags
DROP VIEW IF EXISTS fact_returns;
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
    ON COALESCE(i.internal_sku, oi.internal_sku) = sm.internal_sku;


-- Return rate per SKU with product metadata
DROP VIEW IF EXISTS v_return_rate_by_sku;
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
GROUP BY sm.internal_sku;


-- Customer claims vs inspection-confirmed defects by reason
DROP VIEW IF EXISTS v_claims_vs_confirmed;
CREATE VIEW v_claims_vs_confirmed AS
SELECT
    reason_normalized,
    SUM(CASE WHEN evidence_quality = 'customer_claim_only' THEN 1 ELSE 0 END) AS claims,
    SUM(CASE WHEN evidence_quality = 'confirmed_by_inspection' THEN 1 ELSE 0 END) AS confirmed,
    COUNT(*) AS total
FROM inspections
GROUP BY reason_normalized;


-- Cycle time bucketed into ranges
DROP VIEW IF EXISTS v_cycle_time_buckets;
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
GROUP BY bucket;


-- Disposition mix with financial impact
DROP VIEW IF EXISTS v_disposition_mix;
CREATE VIEW v_disposition_mix AS
SELECT
    i.disposition,
    COUNT(*) AS count,
    SUM(r.refund_amount) AS total_refund,
    ROUND(AVG(r.refund_amount), 2) AS avg_refund
FROM inspections i
JOIN returns r ON i.internal_return_id = r.internal_return_id
GROUP BY i.disposition;
