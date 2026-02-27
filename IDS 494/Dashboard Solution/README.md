# ReturnIQ — Unified Returns Intelligence Dashboard

A Streamlit dashboard that unifies Shopify, Returns Platform, and WMS data into a single source of truth for returns analytics.

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Run the dashboard (auto-generates synthetic data on first launch)
streamlit run app.py
```

That's it. The SQLite database is generated automatically on first run.

---

## What It Answers

| Question | Visual | Tab |
|---|---|---|
| **Why** are items returned? | Reasons bar + Claims vs Confirmed | Executive |
| **Where** is value lost? | Cycle time funnel + Disposition mix | Operations |
| **What** defects repeat? | SKU loss table + Vendor heatmap | Product |
| **How** do operations perform? | Inspector scorecard + Rework rate | Operations |
| **What** should we fix first? | Top SKU priority callout | Product |

---

## Architecture

```
ReturnIQ/
├── app.py                    # Streamlit dashboard (4 tabs)
├── config.py                 # Constants & DB path
├── etl_pipeline.py           # Standalone CLI ETL script
├── requirements.txt
├── data/
│   └── returniq.db           # Auto-generated SQLite DB
├── synthetic/
│   ├── generate_data.py      # Generates 1,200 orders, ~180 returns
│   └── seed_mappings.py      # Raw → normalized reason mappings
├── etl/
│   ├── schema.py             # Table definitions + SQL view management
│   ├── reason_normalizer.py  # 3-tier reason normalization engine
│   ├── load_raw.py           # CSV/JSON staging loaders
│   ├── transform.py          # Staging → canonical transforms
│   └── upload_handler.py     # Live CSV upload validation & rebuild
└── analytics/
    ├── metrics.py            # Python metric calculations
    └── metrics.sql           # SQL view definitions (reference)
```

### Data Layers

1. **Staging** — Raw imports from 3 sources (Shopify, Returns Platform, WMS)
2. **Mapping** — Cross-system ID reconciliation + SKU/reason normalization
3. **Canonical** — Unified `orders`, `order_items`, `returns`, `inspections` tables
4. **Fact View** — `fact_returns` SQL view denormalizing all tables with join-completeness flags
5. **Analytics Views** — `v_return_rate_by_sku`, `v_claims_vs_confirmed`, `v_cycle_time_buckets`, `v_disposition_mix`

### Reason Normalization

`etl/reason_normalizer.py` provides a 3-tier pipeline:
- **Tier 1**: Exact lookup against 20 known raw reasons
- **Tier 2**: Keyword substring matching (5 categories, ~30 keywords)
- **Tier 3**: Fuzzy match via `difflib.get_close_matches` (cutoff=0.6)
- **Default**: "Other"

### Match Confidence

Measures data completeness across sources: % of fact rows where POS, accounting, and inspection data all join successfully. Exposed via `analytics.metrics.match_confidence()`.

---

## ETL Pipeline (CLI)

```bash
# Generate and load mock CSV templates
python etl_pipeline.py --mock

# Load your own CSV files
python etl_pipeline.py --pos orders.csv --returns returns.csv --wms inspections.csv
```

The pipeline stages raw data, normalizes reasons, builds canonical tables, creates SQL views, and reports match confidence.

---

## Demo Narrative (60-90 seconds)

1. **The Problem** (15s): "Returns data lives in 3 systems. Nobody can answer 'what's actually defective vs customer claims?'"
2. **The Solution** (15s): "We unified Shopify, Returns platform, and WMS into one source of truth. 92% of records matched automatically."
3. **The Insights** (45s):
   - ~40% of "Defect" claims aren't confirmed by inspection
   - Top SKU from high-defect vendor drives the most loss
   - Inspection delays add ~2+ days to cycle time
4. **The Action** (15s): "Fix top SKU sourcing = highest-ROI intervention."

---

## Data Model (Synthetic Demo)

- **1,200 orders** over 6 months (Jul-Dec 2024)
- **~180 returns** (15% return rate)
- **60 SKUs** across 10 categories, 12 vendors
- **~8% unmatched records** to demonstrate coverage metric
- Embedded signals: high-defect vendors (A/B/C), problem SKUs (first 10)
