---
name: unified-returns-layer
overview: "Implement a minimal, demo-ready data unification upgrade on top of the existing SQLite + Streamlit stack: canonical fact view, reusable reason normalization module, join completeness confidence metric, SQL metric pack, and a small synthetic seed profile for tonight’s narrative."
todos:
  - id: extract-reason-normalizer
    content: Create shared reason_normalizer module and replace inline normalization usage
    status: pending
  - id: build-fact-layer
    content: Add fact_returns unified table/view built from canonical joins
    status: pending
  - id: compute-confidence
    content: Implement and persist join-completeness match_confidence metric
    status: pending
  - id: author-metrics-sql
    content: Add sql/metrics.sql for required analytics outputs and align Python wrappers
    status: pending
  - id: seed-small-demo
    content: Add compact synthetic seed mode with ~50 mixed returns and 2-3 SKUs
    status: pending
  - id: orchestrate-etl
    content: Add run_etl.py and document run flow in README
    status: pending
isProject: false
---

# Ship-Fast Unification Plan

## Scope and Defaults

- Keep current stack for speed: **SQLite** canonical store + **Streamlit** BI surface.
- Implement your hit-list as additive modules so current app behavior keeps working.
- Deliver both machine-usable outputs (tables/views) and demo-friendly outputs (`metrics.sql`, seeded scenarios).

## Current Integration Points

- Schema and canonical tables already exist in `[IDS 494/Dashboard Solution/etl/schema.py](IDS 494/Dashboard Solution/etl/schema.py)` and `[IDS 494/Dashboard Solution/etl/transform.py](IDS 494/Dashboard Solution/etl/transform.py)`.
- Reason normalization is currently embedded in upload logic (to be extracted).
- `match_confidence` currently uses fixed values during synthetic generation and upload rebuild.

```206:214:IDS 494/Dashboard Solution/synthetic/generate_data.py
        draw = random.random()
        if draw < UNMATCH_RATE:
            confidence = 0.5
            wms_order_id = None
        elif draw < (UNMATCH_RATE + 0.12):
            confidence = 0.8
        else:
            confidence = 1.0
```

## Implementation Steps

1. **Create reusable reason normalization module**

- Add `[IDS 494/Dashboard Solution/etl/reason_normalizer.py](IDS 494/Dashboard Solution/etl/reason_normalizer.py)`.
- Move keyword/map logic out of upload handler into shared functions:
  - exact map lookup (`raw_reason -> normalized_reason`)
  - rules/keyword fallback
  - optional fuzzy fallback (standard library `difflib`) with confidence threshold.
- Update imports in `[IDS 494/Dashboard Solution/etl/upload_handler.py](IDS 494/Dashboard Solution/etl/upload_handler.py)` and `[IDS 494/Dashboard Solution/synthetic/generate_data.py](IDS 494/Dashboard Solution/synthetic/generate_data.py)`.

1. **Add data unification fact layer (single fact output)**

- Add a materialized table or view builder in ETL (preferred: table for predictable demo performance).
- Create `fact_returns` with your target columns:
  - `return_id, order_id, sku, qty, channel, reason_raw, reason_norm, created_ts, inspected_ts, closed_ts, disposition`
- Build from canonical tables (`returns`, `orders`, `order_items`, `inspections`) using left joins to preserve auditability.

1. **Compute match confidence from join completeness**

- Add `[IDS 494/Dashboard Solution/etl/match_confidence.py](IDS 494/Dashboard Solution/etl/match_confidence.py)`.
- Implement deterministic scoring from presence of system links in `id_map_orders`:
  - Shopify present
  - Returns link present
  - WMS link present
- Persist per-order confidence back to `id_map_orders.match_confidence` and expose overall `% complete joins` KPI query.
- Replace hardcoded confidence values in synthetic and upload flows with this calculator.

1. **Create SQL metric pack for BI/demo portability**

- Add `[IDS 494/Dashboard Solution/sql/metrics.sql](IDS 494/Dashboard Solution/sql/metrics.sql)` containing named queries for:
  - return rate by SKU/category
  - claims vs confirmed defects
  - cycle-time buckets
  - disposition mix
- Keep `[IDS 494/Dashboard Solution/analytics/metrics.py](IDS 494/Dashboard Solution/analytics/metrics.py)` as Python wrappers; align query definitions with `metrics.sql` for one source of truth.

1. **Seed compact synthetic demo scenario (~50 returns, 2–3 SKUs)**

- Add a small-profile mode in `[IDS 494/Dashboard Solution/synthetic/generate_data.py](IDS 494/Dashboard Solution/synthetic/generate_data.py)` (e.g., `demo_small=True`) without breaking existing generator.
- Ensure mixed outcomes across reasons/dispositions and intentionally partial joins for confidence demonstration.
- Update `[IDS 494/Dashboard Solution/README.md](IDS 494/Dashboard Solution/README.md)` with a short run path for the compact demo seed.

1. **Wire ETL orchestration for nightly/manual runs**

- Add lightweight runner `[IDS 494/Dashboard Solution/etl/run_etl.py](IDS 494/Dashboard Solution/etl/run_etl.py)` to orchestrate:
  - load raw exports → normalize reasons → rebuild canonical/fact → recompute confidence.
- Keep it CLI-friendly for task scheduler/manual invocation.

## Data Flow (target)

```mermaid
flowchart LR
    posCsv[ShopifyPOS_CSV] --> staging[RawStagingTables]
    qbCsv[AccountingReturns_CSV] --> staging
    wmsCsv[InspectionExport_CSV] --> staging
    staging --> normalize[ReasonNormalizerRulesFuzzy]
    normalize --> canonical[CanonicalTables]
    canonical --> factReturns[FactReturnsTable]
    canonical --> confidence[MatchConfidenceCalc]
    factReturns --> metricsSql[MetricsSQLViews]
    metricsSql --> streamlit[StreamlitDemo]
```



## Acceptance Checks

- ETL run creates/refreshes `fact_returns` and updates `id_map_orders.match_confidence` from actual joins.
- `metrics.sql` executes end-to-end on SQLite and reproduces dashboard-level numbers.
- Demo-small seed produces ~50 returns with at least 2 SKUs and visibly mixed reasons/dispositions.
- README includes minimal commands for: seed, run ETL, launch app.

## Out of Scope (for this pass)

- Real-time webhooks integration.
- Expanded defect taxonomy and cost model (captured as next-phase enhancements).

