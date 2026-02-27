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
├── app.py                    # Streamlit dashboard
├── config.py                 # Constants & DB path
├── requirements.txt
├── data/
│   └── returniq.db           # Auto-generated SQLite DB
├── synthetic/
│   ├── generate_data.py      # Generates 5K orders, ~750 returns
│   └── seed_mappings.py      # Raw → normalized reason mappings
├── etl/
│   ├── schema.py             # SQLite table definitions
│   ├── load_raw.py           # CSV/JSON staging loaders
│   └── transform.py          # Staging → canonical transforms
└── analytics/
    └── metrics.py            # All metric calculations
```

---

## Demo Narrative (60–90 seconds)

1. **The Problem** (15s): "Returns data lives in 3 systems. Nobody can answer 'what's actually defective vs customer claims?'"
2. **The Solution** (15s): "We unified Shopify, Returns platform, and WMS into one source of truth. 92% of records matched automatically."
3. **The Insights** (45s):
   - ~40% of "Defect" claims aren't confirmed by inspection
   - Top SKU from high-defect vendor drives the most loss
   - Inspection delays add ~2+ days to cycle time
4. **The Action** (15s): "Fix top SKU sourcing = highest-ROI intervention."

---

## Data Model

- **5,000 orders** over 6 months (Jul–Dec 2024)
- **~750 returns** (15% return rate)
- **200 SKUs** across 10 categories, 25 vendors
- **~8% unmatched records** to demonstrate coverage metric
- Embedded signals: high-defect vendors (A/B/C), problem SKUs (first 10)
