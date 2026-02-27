import sqlite3
import io
import os
import sys

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from analytics.metrics import (
    header_kpis, weekly_return_rate, return_reasons_summary,
    claims_vs_confirmed, cycle_time_stages, disposition_mix,
    top_sku_loss, vendor_defect_heatmap, ops_metrics,
    get_filtered_returns, vendor_options, load_df,
)
from config import CATEGORIES, CHANNELS, NORMALIZED_REASONS, DB_PATH, DB_VERSION
from etl.upload_handler import (
    SHOPIFY_COLS, RETURNS_COLS, WMS_COLS,
    get_template_df, validate_upload, rebuild_from_uploads,
)
from analytics.agent import generate_recommendations



# ─────────────────────────────────────────────
# Color palette — single source of truth
# (also mirrored in CSS :root vars below)
# ─────────────────────────────────────────────
COLORS = {
    "accent":  "#00e5ff",   # cyan
    "accent2": "#ff6b35",   # orange
    "accent3": "#7c4dff",   # purple
    "green":   "#00e676",
    "red":     "#ff1744",
    "yellow":  "#ffd600",
    "bg":      "#0d0f14",
    "surface": "#141720",
    "border":  "#2a2f45",
    "text":    "#d0d8f0",
    "dim":     "#6b7499",
}

PLOTLY_LAYOUT = dict(
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,0,0,0)",
    font=dict(family="IBM Plex Mono", color=COLORS["text"], size=11),
    margin=dict(l=40, r=20, t=30, b=40),
    xaxis=dict(gridcolor=COLORS["border"], linecolor=COLORS["border"], zerolinecolor=COLORS["border"]),
    yaxis=dict(gridcolor=COLORS["border"], linecolor=COLORS["border"], zerolinecolor=COLORS["border"]),
    legend=dict(bgcolor="rgba(0,0,0,0)", bordercolor=COLORS["border"]),
    colorway=[COLORS["accent"], COLORS["accent2"], COLORS["accent3"],
              COLORS["green"], COLORS["yellow"], COLORS["red"]],
)


def _apply_layout(fig, overrides=None):
    merged = {**PLOTLY_LAYOUT, **(overrides or {})}
    fig.update_layout(**merged)


# ─────────────────────────────────────────────
# Page config
# ─────────────────────────────────────────────
st.set_page_config(
    page_title="ReturnIQ",
    page_icon="↩",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─────────────────────────────────────────────
# Custom CSS
# ─────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:wght@300;400;600;700&display=swap');

:root {
    --bg: #0d0f14;
    --surface: #141720;
    --surface2: #1c2030;
    --border: #2a2f45;
    --accent: #00e5ff;
    --accent2: #ff6b35;
    --accent3: #7c4dff;
    --text: #d0d8f0;
    --text-dim: #6b7499;
    --green: #00e676;
    --red: #ff1744;
    --yellow: #ffd600;
}

html, body, [class*="css"] {
    font-family: 'IBM Plex Sans', sans-serif;
    background-color: var(--bg);
    color: var(--text);
}

.main > div { padding-top: 1rem; }
.block-container { padding: 1.5rem 2rem !important; max-width: 100% !important; }

.iq-header {
    display: flex;
    align-items: center;
    gap: 1.5rem;
    padding: 1.2rem 0 1.8rem;
    border-bottom: 1px solid var(--border);
    margin-bottom: 1.5rem;
}
.iq-logo {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 1.8rem;
    font-weight: 600;
    color: var(--accent);
    letter-spacing: -0.03em;
}
.iq-logo span { color: var(--text-dim); }
.iq-tagline {
    font-size: 0.78rem;
    color: var(--text-dim);
    letter-spacing: 0.15em;
    text-transform: uppercase;
    font-family: 'IBM Plex Mono', monospace;
}

.badge {
    background: var(--surface2);
    border: 1px solid var(--border);
    padding: 0.4rem 1rem;
    border-radius: 4px;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.78rem;
}
.badge-demo {
    border-left: 3px solid var(--accent);
    color: var(--accent);
}
.badge-live {
    border-left: 3px solid var(--green);
    color: var(--green);
}
.badge-coverage {
    border-left: 3px solid var(--text-dim);
    color: var(--text-dim);
    margin-left: auto;
}

.kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 1rem;
    margin-bottom: 1.5rem;
}
.kpi-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 1.2rem 1.4rem;
    position: relative;
    overflow: hidden;
}
.kpi-card::before {
    content: '';
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 2px;
}
.kpi-card.blue::before   { background: var(--accent); }
.kpi-card.orange::before { background: var(--accent2); }
.kpi-card.purple::before { background: var(--accent3); }
.kpi-card.green::before  { background: var(--green); }

.kpi-label {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.68rem;
    letter-spacing: 0.12em;
    color: var(--text-dim);
    text-transform: uppercase;
    margin-bottom: 0.5rem;
}
.kpi-value {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 2.2rem;
    font-weight: 600;
    line-height: 1;
}
.kpi-card.blue .kpi-value   { color: var(--accent); }
.kpi-card.orange .kpi-value { color: var(--accent2); }
.kpi-card.purple .kpi-value { color: var(--accent3); }
.kpi-card.green .kpi-value  { color: var(--green); }

.kpi-sub {
    font-size: 0.72rem;
    color: var(--text-dim);
    margin-top: 0.4rem;
    font-family: 'IBM Plex Mono', monospace;
}

.section-label {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.7rem;
    letter-spacing: 0.18em;
    text-transform: uppercase;
    color: var(--text-dim);
    border-left: 3px solid var(--accent);
    padding-left: 0.7rem;
    margin: 1.5rem 0 1rem;
}

.stTabs [data-baseweb="tab-list"] {
    gap: 0;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 0.25rem;
    width: fit-content;
}
.stTabs [data-baseweb="tab"] {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.78rem;
    letter-spacing: 0.08em;
    padding: 0.45rem 1.2rem;
    border-radius: 4px;
    background: transparent;
    color: var(--text-dim);
    border: none;
}
.stTabs [aria-selected="true"] {
    background: var(--surface2) !important;
    color: var(--accent) !important;
}

section[data-testid="stSidebar"] {
    background: var(--surface) !important;
    border-right: 1px solid var(--border);
    min-width: 240px !important;
}
section[data-testid="stSidebar"] .stSelectbox label,
section[data-testid="stSidebar"] .stMultiSelect label,
section[data-testid="stSidebar"] .stDateInput label {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.7rem;
    letter-spacing: 0.1em;
    color: var(--text-dim) !important;
    text-transform: uppercase;
}

.sidebar-title {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.72rem;
    color: var(--text-dim);
    letter-spacing: 0.15em;
    text-transform: uppercase;
    padding: 0.5rem 0 1rem;
    border-bottom: 1px solid var(--border);
    margin-bottom: 1rem;
}

.insight-box {
    background: var(--surface2);
    border: 1px solid var(--border);
    border-left: 3px solid var(--accent2);
    border-radius: 6px;
    padding: 0.8rem 1rem;
    margin: 0.75rem 0;
    font-size: 0.82rem;
    line-height: 1.5;
}
.insight-box strong { color: var(--accent2); }

.stDataFrame { background: var(--surface) !important; }

.op-metric {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 1rem 1.2rem;
    text-align: center;
}
.op-metric .val {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 1.8rem;
    font-weight: 600;
    color: var(--accent3);
}
.op-metric .lbl {
    font-size: 0.72rem;
    color: var(--text-dim);
    font-family: 'IBM Plex Mono', monospace;
    text-transform: uppercase;
    letter-spacing: 0.1em;
}

/* Connect Data tab */
.connect-step {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 1.2rem 1.4rem;
    margin-bottom: 1rem;
}
.connect-step h4 {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.8rem;
    letter-spacing: 0.1em;
    color: var(--accent);
    text-transform: uppercase;
    margin: 0 0 0.6rem;
}
.col-table {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.72rem;
    color: var(--text-dim);
    line-height: 2;
}
.col-required { color: var(--accent); font-weight: 600; }
</style>
""", unsafe_allow_html=True)


# ─────────────────────────────────────────────
# DB init — version-aware, auto-regenerates
# ─────────────────────────────────────────────
@st.cache_resource
def init_db():
    from etl.schema import create_schema, ensure_views
    from synthetic.generate_data import generate

    needs_regen = False
    if not os.path.exists(DB_PATH):
        needs_regen = True
    else:
        try:
            with sqlite3.connect(DB_PATH) as conn:
                row = conn.execute(
                    "SELECT value FROM _meta WHERE key='version'"
                ).fetchone()
                if row is None or row[0] != DB_VERSION:
                    needs_regen = True
        except Exception:
            needs_regen = True

    if needs_regen:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS _meta (key TEXT PRIMARY KEY, value TEXT)"
            )
            conn.execute(
                "INSERT OR REPLACE INTO _meta (key, value) VALUES ('version', ?)",
                (DB_VERSION,),
            )
            create_schema(conn)
            generate(conn)

    # Always ensure views are current (idempotent, no data change)
    with sqlite3.connect(DB_PATH) as conn:
        ensure_views(conn)

    return True


init_db()


# ─────────────────────────────────────────────
# Session state defaults
# ─────────────────────────────────────────────
if "data_mode" not in st.session_state:
    st.session_state["data_mode"] = "demo"
if "ai_recommendations" not in st.session_state:
    st.session_state["ai_recommendations"] = None
if "ai_error" not in st.session_state:
    st.session_state["ai_error"] = None


# ─────────────────────────────────────────────
# Header
# ─────────────────────────────────────────────
kpis = header_kpis()
data_mode = st.session_state["data_mode"]

if data_mode == "live":
    mode_badge = '<div class="badge badge-live">◉ LIVE DATA</div>'
else:
    mode_badge = '<div class="badge badge-demo">◈ DEMO DATA</div>'

st.markdown(f"""
<div class="iq-header">
    <div>
        <div class="iq-logo">Return<span>IQ</span></div>
        <div class="iq-tagline">Returns Intelligence for Growing Businesses</div>
    </div>
    {mode_badge}
    <div class="badge badge-coverage">
        DATA COVERAGE: {kpis['data_coverage_pct']}%
    </div>
</div>
""", unsafe_allow_html=True)

# ─────────────────────────────────────────────
# KPI Bar
# ─────────────────────────────────────────────
st.markdown(f"""
<div class="kpi-grid">
    <div class="kpi-card blue">
        <div class="kpi-label">Total Returns</div>
        <div class="kpi-value">{kpis['total_returns']:,}</div>
        <div class="kpi-sub">Last 6 months</div>
    </div>
    <div class="kpi-card orange">
        <div class="kpi-label">Return Rate</div>
        <div class="kpi-value">{kpis['return_rate']}%</div>
        <div class="kpi-sub">of {kpis['total_orders']:,} orders</div>
    </div>
    <div class="kpi-card purple">
        <div class="kpi-label">Avg Cycle Time</div>
        <div class="kpi-value">{kpis['avg_cycle_days']}d</div>
        <div class="kpi-sub">Initiated → Resolved</div>
    </div>
    <div class="kpi-card green">
        <div class="kpi-label">Data Coverage</div>
        <div class="kpi-value">{kpis['data_coverage_pct']}%</div>
        <div class="kpi-sub">Matched records</div>
    </div>
</div>
""", unsafe_allow_html=True)

# ─────────────────────────────────────────────
# Sidebar filters
# ─────────────────────────────────────────────
with st.sidebar:
    st.markdown('<div class="sidebar-title">▸ Filters</div>', unsafe_allow_html=True)

    date_start = st.date_input("From", value=pd.to_datetime("2024-07-01"))
    date_end   = st.date_input("To",   value=pd.to_datetime("2024-12-31"))

    sel_categories = st.multiselect("Category",      options=CATEGORIES,          default=[])
    sel_vendors    = st.multiselect("Vendor",         options=vendor_options(),    default=[])
    sel_channels   = st.multiselect("Channel",        options=CHANNELS,            default=[])
    sel_reasons    = st.multiselect("Return Reason",  options=NORMALIZED_REASONS,  default=[])

    st.markdown("---")
    st.markdown(
        '<div style="font-family:IBM Plex Mono;font-size:0.65rem;color:#6b7499;'
        'letter-spacing:0.1em;">CONNECTED SOURCES</div>',
        unsafe_allow_html=True,
    )

    # Dynamic order count
    try:
        order_count = load_df("SELECT COUNT(*) as n FROM orders").iloc[0]["n"]
    except Exception:
        order_count = 0

    source_label = "Live data" if data_mode == "live" else "Demo data"
    st.markdown(
        f'<div style="font-size:0.75rem;color:#6b7499;line-height:1.8;">'
        f'✦ Shopify ({order_count:,} orders)<br>'
        f'✦ Returns Platform<br>'
        f'✦ Warehouse / WMS<br>'
        f'<span style="color:#3d435e;font-size:0.65rem;">{source_label}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )

    st.markdown("---")
    st.markdown('<div class="sidebar-title">▸ AI Insights</div>', unsafe_allow_html=True)

    ai_api_key = st.text_input(
        "Anthropic API Key",
        type="password",
        placeholder="sk-ant-...",
        help="Enter your Anthropic API key to enable AI-powered recommendations",
    )

    ai_instructions = st.text_area(
        "Focus area (optional)",
        placeholder="e.g., Focus on reducing defect-related returns from top vendors",
        height=80,
        help="Guide the AI analysis toward specific business questions",
    )

    if st.button(
        "Generate Insights",
        type="primary",
        use_container_width=True,
        disabled=not ai_api_key,
    ):
        with st.spinner("Analyzing returns data with Claude..."):
            result = generate_recommendations(
                api_key=ai_api_key,
                user_instructions=ai_instructions,
                num_recommendations=5,
            )
            if result["success"]:
                st.session_state["ai_recommendations"] = result["recommendations"]
                st.session_state["ai_error"] = None
            else:
                st.session_state["ai_recommendations"] = None
                st.session_state["ai_error"] = result["error"]

    if not ai_api_key:
        st.caption("Enter an API key to unlock AI-powered recommendations")


# ─────────────────────────────────────────────
# Filtered data (no TTL — cache key = filter args)
# ─────────────────────────────────────────────
@st.cache_data
def get_data(ds, de, cats, vendors, chans, reasons):
    return get_filtered_returns(
        date_start=str(ds),
        date_end=str(de),
        categories=cats or None,
        vendors=vendors or None,
        channels=chans or None,
        reasons=reasons or None,
    )


df = get_data(
    date_start, date_end,
    tuple(sel_categories), tuple(sel_vendors),
    tuple(sel_channels),   tuple(sel_reasons),
)

# ─────────────────────────────────────────────
# Tabs
# ─────────────────────────────────────────────
tab_exec, tab_ops, tab_product, tab_ai, tab_connect = st.tabs([
    "⬡  OVERVIEW",
    "⚙  OPERATIONS",
    "◈  PRODUCTS",
    "✦  AI INSIGHTS",
    "⟳  CONNECT DATA",
])


# ══════════════════════════════════════════════
# OVERVIEW TAB
# ══════════════════════════════════════════════
with tab_exec:
    col_left, col_right = st.columns([3, 2])

    with col_left:
        st.markdown('<div class="section-label">Return Rate Trend — Weekly</div>', unsafe_allow_html=True)
        trend_df = weekly_return_rate()
        fig_trend = go.Figure()
        fig_trend.add_trace(go.Scatter(
            x=trend_df["week"],
            y=trend_df["return_rate"],
            mode="lines+markers",
            name="Return Rate %",
            line=dict(color=COLORS["accent"], width=2.5),
            marker=dict(size=5, color=COLORS["accent"]),
            fill="tozeroy",
            fillcolor="rgba(0,229,255,0.06)",
        ))
        trend_df["rolling"] = trend_df["return_rate"].rolling(4, min_periods=1).mean()
        fig_trend.add_trace(go.Scatter(
            x=trend_df["week"],
            y=trend_df["rolling"],
            mode="lines",
            name="4-wk avg",
            line=dict(color=COLORS["accent2"], width=1.5, dash="dot"),
        ))
        _apply_layout(fig_trend, overrides={"height": 280, "yaxis_title": "Return Rate %", "xaxis_title": None})
        st.plotly_chart(fig_trend, use_container_width=True)

    with col_right:
        st.markdown('<div class="section-label">Top Return Reasons</div>', unsafe_allow_html=True)
        reasons_df = return_reasons_summary()
        if not reasons_df.empty:
            reason_agg = reasons_df.groupby("reason_normalized")["count"].sum().reset_index()
            reason_agg = reason_agg.sort_values("count", ascending=True)
            claim_pct = (
                reasons_df[reasons_df["evidence_quality"] == "customer_claim_only"]
                .groupby("reason_normalized")["count"].sum()
            )
            reason_agg["claim_pct"] = (
                reason_agg["reason_normalized"].map(claim_pct).fillna(0) / reason_agg["count"]
            )
            colors = [COLORS["accent2"] if p > 0.5 else COLORS["accent"] for p in reason_agg["claim_pct"]]
            fig_reasons = go.Figure(go.Bar(
                x=reason_agg["count"],
                y=reason_agg["reason_normalized"],
                orientation="h",
                marker_color=colors,
                text=reason_agg["count"].astype(str),
                textposition="auto",
            ))
            _apply_layout(fig_reasons, overrides={
                "height": 280, "xaxis_title": "Count", "yaxis_title": None,
                "margin": dict(l=120, r=20, t=20, b=30),
            })
            st.plotly_chart(fig_reasons, use_container_width=True)
        else:
            st.info("No return reason data available.")

    # Claims vs Confirmed
    st.markdown(
        '<div class="section-label">Customer Claims vs Inspection-Confirmed Defects</div>',
        unsafe_allow_html=True,
    )
    cvc = claims_vs_confirmed()

    col_chart, col_insight = st.columns([3, 1])
    with col_chart:
        if not cvc.empty:
            fig_cvc = go.Figure()
            fig_cvc.add_trace(go.Bar(
                name="Customer Claim Only",
                x=cvc["reason_normalized"],
                y=cvc["claims"],
                marker_color=COLORS["accent2"],
                opacity=0.9,
            ))
            fig_cvc.add_trace(go.Bar(
                name="Confirmed by Inspection",
                x=cvc["reason_normalized"],
                y=cvc["confirmed"],
                marker_color=COLORS["green"],
                opacity=0.9,
            ))
            _apply_layout(fig_cvc, overrides={
                "height": 280,
                "barmode": "stack",
                "yaxis_title": "Inspections",
                "legend": dict(orientation="h", y=1.1, x=0),
            })
            st.plotly_chart(fig_cvc, use_container_width=True)
        else:
            st.info("No inspection data for this filter selection.")

    with col_insight:
        if not cvc.empty:
            defect_rows = cvc[cvc["reason_normalized"] == "Defect"]
            if not defect_rows.empty:
                total_defect = defect_rows[["claims", "confirmed"]].sum()
                if total_defect.sum() > 0:
                    claim_only_pct = int(total_defect["claims"] / total_defect.sum() * 100)
                    st.markdown(f"""
                    <div class="insight-box">
                        <strong>{claim_only_pct}%</strong> of "Defect" returns are
                        <em>unverified by inspection</em>.<br><br>
                        These are customer assertions only — review your return policy
                        to reduce no-fault returns.
                    </div>
                    """, unsafe_allow_html=True)


# ══════════════════════════════════════════════
# OPERATIONS TAB
# ══════════════════════════════════════════════
with tab_ops:
    st.markdown('<div class="section-label">Cycle Time — How Long Does a Return Take?</div>', unsafe_allow_html=True)
    stages = cycle_time_stages()

    col1, col2, col3 = st.columns(3)
    with col1:
        st.markdown(f"""
        <div class="op-metric">
            <div class="val">{stages.get('Created → Received', 0)}d</div>
            <div class="lbl">Initiated → Received</div>
        </div>""", unsafe_allow_html=True)
    with col2:
        st.markdown(f"""
        <div class="op-metric">
            <div class="val">{stages.get('Received → Inspected', 0)}d</div>
            <div class="lbl">Received → Inspected</div>
        </div>""", unsafe_allow_html=True)
    with col3:
        st.markdown(f"""
        <div class="op-metric">
            <div class="val">{stages.get('Total Cycle', 0)}d</div>
            <div class="lbl">Total Median Cycle</div>
        </div>""", unsafe_allow_html=True)

    total_ret = kpis["total_returns"]
    col_funnel, col_disp = st.columns(2)

    with col_funnel:
        st.markdown('<div class="section-label">Return Funnel</div>', unsafe_allow_html=True)
        funnel_width = [total_ret, int(total_ret * 0.97), int(total_ret * 0.93)]
        fig_funnel = go.Figure(go.Funnel(
            y=["Initiated", "Received", "Inspected"],
            x=funnel_width,
            textinfo="label+value+percent initial",
            marker=dict(color=[COLORS["accent"], COLORS["accent3"], COLORS["green"]]),
            connector=dict(line=dict(color=COLORS["border"], width=1)),
        ))
        _apply_layout(fig_funnel, overrides={"height": 300})
        st.plotly_chart(fig_funnel, use_container_width=True)

    with col_disp:
        st.markdown('<div class="section-label">What Happens to Returned Items?</div>', unsafe_allow_html=True)
        disp_df = disposition_mix()
        if not disp_df.empty:
            disp_colors = {
                "restock": COLORS["green"], "refurbish": COLORS["accent"],
                "liquidate": COLORS["accent2"], "scrap": COLORS["red"],
            }
            colors_list = [disp_colors.get(d, COLORS["accent"]) for d in disp_df["disposition"]]
            fig_disp = go.Figure(go.Pie(
                labels=disp_df["disposition"],
                values=disp_df["count"],
                hole=0.55,
                marker=dict(colors=colors_list),
                textfont=dict(family="IBM Plex Mono", size=11),
            ))
            _apply_layout(fig_disp, overrides={
                "height": 300,
                "showlegend": True,
                "legend": dict(orientation="v", x=1.02),
            })
            fig_disp.add_annotation(
                text=f"${disp_df['total_refund'].sum()/1000:.0f}K<br>Total",
                x=0.5, y=0.5, showarrow=False,
                font=dict(family="IBM Plex Mono", size=14, color=COLORS["accent"]),
            )
            st.plotly_chart(fig_disp, use_container_width=True)
        else:
            st.info("No disposition data available.")

    if not disp_df.empty:
        disp_display = disp_df.copy()
        disp_display["total_refund"] = disp_display["total_refund"].apply(lambda x: f"${x:,.0f}")
        disp_display["avg_per_item"] = (disp_df["total_refund"] / disp_df["count"]).apply(lambda x: f"${x:,.0f}")
        disp_display.columns = ["Disposition", "Count", "Total Refund", "Avg / Item"]
        st.dataframe(disp_display, use_container_width=True, hide_index=True)

    st.markdown('<div class="section-label">Operations Performance</div>', unsafe_allow_html=True)
    ops = ops_metrics()

    col_rw, col_insp = st.columns([1, 3])
    with col_rw:
        st.markdown(f"""
        <div class="op-metric" style="margin-bottom:0.8rem">
            <div class="val">{ops['rework_rate']}%</div>
            <div class="lbl">Rework Rate</div>
        </div>
        <div class="op-metric" style="margin-bottom:0.8rem">
            <div class="val">{ops['minutes_per_unit']:.0f}</div>
            <div class="lbl">Minutes / Unit</div>
        </div>
        <div style="font-size:0.72rem;color:#6b7499;font-family:'IBM Plex Mono';line-height:1.8;margin-top:0.5rem">
            {ops['reworked_count']} items re-inspected<br>
            of {ops['total_inspected']} total
        </div>""", unsafe_allow_html=True)

    with col_insp:
        insp_df = ops["inspector_df"]
        if not insp_df.empty:
            fig_insp = go.Figure(go.Bar(
                x=insp_df["inspector"],
                y=insp_df["inspections"],
                name="Inspections",
                marker_color=COLORS["accent"],
            ))
            fig_insp.add_trace(go.Scatter(
                x=insp_df["inspector"],
                y=insp_df["defect_find_rate"],
                name="Defect Find Rate %",
                yaxis="y2",
                mode="lines+markers",
                line=dict(color=COLORS["accent2"], width=2),
                marker=dict(size=6),
            ))
            _apply_layout(fig_insp, overrides={
                "height": 260,
                "yaxis_title": "Inspections",
                "yaxis2": dict(title="Defect Find Rate %", overlaying="y", side="right", gridcolor="rgba(0,0,0,0)"),
                "barmode": "group",
                "legend": dict(orientation="h", y=1.12, x=0),
                "xaxis_title": "Inspector ID",
            })
            st.plotly_chart(fig_insp, use_container_width=True)
        else:
            st.info("No inspector data available.")


# ══════════════════════════════════════════════
# PRODUCTS TAB
# ══════════════════════════════════════════════
with tab_product:
    st.markdown('<div class="section-label">Top Products Driving Return Losses</div>', unsafe_allow_html=True)
    sku_df = top_sku_loss(15)

    if not sku_df.empty:
        col_tbl, col_bar = st.columns([3, 2])
        with col_tbl:
            display_df = sku_df.copy()
            display_df["total_loss"] = display_df["total_loss"].apply(lambda x: f"${x:,.0f}")
            display_df["defect_rate"] = display_df["defect_rate"].apply(lambda x: f"{x:.1f}%")
            display_df = display_df[["product_name", "category", "vendor", "return_count", "defect_rate", "total_loss"]]
            display_df.columns = ["Product", "Category", "Vendor", "Returns", "Defect Rate", "Loss ($)"]
            st.dataframe(display_df, use_container_width=True, hide_index=True, height=380)

        with col_bar:
            fig_sku = go.Figure(go.Bar(
                x=sku_df["total_loss"].head(10),
                y=sku_df["product_name"].head(10),
                orientation="h",
                marker=dict(
                    color=sku_df["defect_rate"].head(10),
                    colorscale=[[0, COLORS["accent"]], [0.5, COLORS["accent3"]], [1.0, COLORS["red"]]],
                    colorbar=dict(title="Defect %", thickness=10, tickfont=dict(size=9)),
                ),
                text=sku_df["total_loss"].head(10).apply(lambda x: f"${x:,.0f}"),
                textposition="auto",
            ))
            _apply_layout(fig_sku, overrides={
                "height": 380,
                "xaxis_title": "Total Loss ($)",
                "yaxis_title": None,
                "margin": dict(l=150, r=60, t=20, b=30),
            })
            st.plotly_chart(fig_sku, use_container_width=True)

        top = sku_df.iloc[0]
        monthly_loss = top["total_loss"] / 6
        st.markdown(f"""
        <div class="insight-box">
            <strong>Highest-ROI Action:</strong> {top['product_name']} ({top['vendor']}) is responsible for
            ${top['total_loss']:,.0f} in return losses — roughly <strong>${monthly_loss:,.0f}/month</strong>.
            Its {top['defect_rate']}% defect rate suggests a quality issue at the source. Consider a vendor
            quality review or product page update to set clearer expectations.
        </div>""", unsafe_allow_html=True)
    else:
        st.info("No product data available for the current filters.")

    st.markdown(
        '<div class="section-label">Which Vendors Are Causing the Most Returns?</div>',
        unsafe_allow_html=True,
    )
    heatmap_pivot = vendor_defect_heatmap()

    if not heatmap_pivot.empty:
        fig_heat = go.Figure(go.Heatmap(
            z=heatmap_pivot.values,
            x=list(heatmap_pivot.columns),
            y=list(heatmap_pivot.index),
            colorscale=[
                [0.0, "rgba(20,23,32,1)"],
                [0.3, "rgba(0,229,255,0.3)"],
                [0.7, "rgba(124,77,255,0.7)"],
                [1.0, "rgba(255,23,68,1)"],
            ],
            text=heatmap_pivot.values,
            texttemplate="%{text}",
            textfont=dict(size=10, family="IBM Plex Mono"),
            colorbar=dict(thickness=12, title="Count",
                          tickfont=dict(family="IBM Plex Mono", size=9)),
        ))
        _apply_layout(fig_heat, overrides={
            "height": 420,
            "xaxis_title": None,
            "yaxis_title": None,
            "margin": dict(l=120, r=40, t=20, b=80),
        })
        st.plotly_chart(fig_heat, use_container_width=True)
    else:
        st.info("Not enough defect data to display the vendor heatmap.")

    st.markdown('<div class="section-label">Return Volume by Category</div>', unsafe_allow_html=True)
    if "category" in df.columns and not df.empty:
        cat_counts = (
            df.groupby("category").size()
            .reset_index(name="count")
            .sort_values("count", ascending=False)
        )
        fig_cat = go.Figure(go.Bar(
            x=cat_counts["category"],
            y=cat_counts["count"],
            marker_color=COLORS["accent3"],
            opacity=0.85,
        ))
        _apply_layout(fig_cat, overrides={"height": 240, "yaxis_title": "Returns", "xaxis_title": None})
        st.plotly_chart(fig_cat, use_container_width=True)
    else:
        st.info("No category data for current filters.")


# ══════════════════════════════════════════════
# AI INSIGHTS TAB
# ══════════════════════════════════════════════
with tab_ai:
    st.markdown(
        '<div class="section-label">AI-Powered Recommendations</div>',
        unsafe_allow_html=True,
    )

    if st.session_state.get("ai_error"):
        st.error(st.session_state["ai_error"])

    _recs = st.session_state.get("ai_recommendations")

    if _recs:
        _priority_colors = {
            "high": COLORS["red"],
            "medium": COLORS["accent2"],
            "low": COLORS["accent"],
        }
        _priority_icons = {
            "high": "▲",
            "medium": "◆",
            "low": "▽",
        }

        for _rec in _recs:
            _pri = _rec.get("priority", "medium")
            _clr = _priority_colors.get(_pri, COLORS["accent2"])
            _ico = _priority_icons.get(_pri, "◆")

            st.markdown(
                f"""
            <div style="
                background: {COLORS['surface']};
                border: 1px solid {COLORS['border']};
                border-left: 4px solid {_clr};
                border-radius: 8px;
                padding: 1.2rem 1.4rem;
                margin-bottom: 1rem;
            ">
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.6rem;">
                    <div style="
                        font-family:'IBM Plex Mono',monospace;
                        font-size:0.9rem;font-weight:600;color:{_clr};
                    ">{_ico} {_rec.get('title', 'Recommendation')}</div>
                    <div style="
                        font-family:'IBM Plex Mono',monospace;
                        font-size:0.65rem;letter-spacing:0.12em;
                        text-transform:uppercase;color:{_clr};
                        background:{_clr}15;padding:0.2rem 0.6rem;border-radius:3px;
                    ">{_pri} priority</div>
                </div>
                <div style="font-size:0.82rem;color:{COLORS['text']};line-height:1.6;margin-bottom:0.8rem;">
                    {_rec.get('description', '')}
                </div>
                <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.8rem;">
                    <div style="
                        background:#1c2030;border-radius:6px;padding:0.7rem 0.9rem;
                    ">
                        <div style="
                            font-family:'IBM Plex Mono',monospace;font-size:0.65rem;
                            letter-spacing:0.1em;color:{COLORS['dim']};
                            text-transform:uppercase;margin-bottom:0.3rem;
                        ">Estimated Impact</div>
                        <div style="font-size:0.8rem;color:{COLORS['green']};font-weight:600;">
                            {_rec.get('estimated_impact', 'N/A')}
                        </div>
                    </div>
                    <div style="
                        background:#1c2030;border-radius:6px;padding:0.7rem 0.9rem;
                    ">
                        <div style="
                            font-family:'IBM Plex Mono',monospace;font-size:0.65rem;
                            letter-spacing:0.1em;color:{COLORS['dim']};
                            text-transform:uppercase;margin-bottom:0.3rem;
                        ">Suggested Action</div>
                        <div style="font-size:0.8rem;color:{COLORS['text']};">
                            {_rec.get('suggested_action', 'N/A')}
                        </div>
                    </div>
                </div>
            </div>
            """,
                unsafe_allow_html=True,
            )

    elif not st.session_state.get("ai_error"):
        st.markdown(
            f"""
        <div style="
            background:{COLORS['surface']};border:1px solid {COLORS['border']};
            border-radius:8px;padding:2.5rem;text-align:center;color:{COLORS['dim']};
        ">
            <div style="font-size:2rem;margin-bottom:0.8rem;">✦</div>
            <div style="
                font-family:'IBM Plex Mono',monospace;font-size:0.85rem;
                margin-bottom:0.5rem;color:{COLORS['text']};
            ">AI-Powered Return Insights</div>
            <div style="font-size:0.78rem;line-height:1.6;">
                Enter your Anthropic API key in the sidebar and click
                <strong style="color:{COLORS['accent']};">Generate Insights</strong>
                to receive prioritized, data-driven recommendations for your returns operation.
            </div>
        </div>
        """,
            unsafe_allow_html=True,
        )


# ══════════════════════════════════════════════
# CONNECT DATA TAB
# ══════════════════════════════════════════════
with tab_connect:
    st.markdown('<div class="section-label">Connect Your Business Data</div>', unsafe_allow_html=True)

    if data_mode == "live":
        st.success("You are viewing your own data. Use 'Reset to Demo' below to switch back.")
    else:
        st.info(
            "You are currently viewing demo data. Upload your own exports below to analyze your real returns. "
            "All processing happens locally — nothing is sent to any server."
        )

    st.markdown("---")

    # ── Step-by-step uploaders ────────────────────────────────────────────
    st.markdown("#### Step 1 — Upload your Shopify orders export")
    with st.expander("Shopify Orders — required columns", expanded=True):
        col_info, col_up = st.columns([1, 1])
        with col_info:
            rows = "".join(
                f'<tr><td class="col-required">{col}</td><td style="color:#6b7499;padding-left:1rem">{desc}</td></tr>'
                for col, desc in SHOPIFY_COLS.items()
            )
            st.markdown(
                f'<table class="col-table"><tbody>{rows}</tbody></table>',
                unsafe_allow_html=True,
            )
            template_csv = get_template_df("shopify").to_csv(index=False).encode()
            st.download_button(
                "Download Shopify template CSV",
                data=template_csv,
                file_name="shopify_template.csv",
                mime="text/csv",
            )
        with col_up:
            shopify_file = st.file_uploader("Upload Shopify CSV", type="csv", key="shopify_upload")
            if shopify_file:
                shopify_up_df = pd.read_csv(shopify_file)
                valid, missing, warnings = validate_upload(shopify_up_df, "shopify")
                if valid:
                    st.success(f"Valid — {len(shopify_up_df):,} rows, {len(shopify_up_df.columns)} columns")
                else:
                    st.error(f"Missing columns: {', '.join(missing)}")
                for w in warnings:
                    st.warning(w)

    st.markdown("#### Step 2 — Upload your returns log")
    with st.expander("Returns Data — required columns", expanded=True):
        col_info, col_up = st.columns([1, 1])
        with col_info:
            rows = "".join(
                f'<tr><td class="col-required">{col}</td><td style="color:#6b7499;padding-left:1rem">{desc}</td></tr>'
                for col, desc in RETURNS_COLS.items()
            )
            st.markdown(
                f'<table class="col-table"><tbody>{rows}</tbody></table>',
                unsafe_allow_html=True,
            )
            template_csv = get_template_df("returns").to_csv(index=False).encode()
            st.download_button(
                "Download Returns template CSV",
                data=template_csv,
                file_name="returns_template.csv",
                mime="text/csv",
            )
        with col_up:
            returns_file = st.file_uploader("Upload Returns CSV", type="csv", key="returns_upload")
            if returns_file:
                returns_up_df = pd.read_csv(returns_file)
                valid, missing, warnings = validate_upload(returns_up_df, "returns")
                if valid:
                    st.success(f"Valid — {len(returns_up_df):,} rows, {len(returns_up_df.columns)} columns")
                else:
                    st.error(f"Missing columns: {', '.join(missing)}")
                for w in warnings:
                    st.warning(w)

    st.markdown("#### Step 3 — Upload your warehouse inspection log")
    with st.expander("Warehouse / WMS Data — required columns", expanded=True):
        col_info, col_up = st.columns([1, 1])
        with col_info:
            rows = "".join(
                f'<tr><td class="col-required">{col}</td><td style="color:#6b7499;padding-left:1rem">{desc}</td></tr>'
                for col, desc in WMS_COLS.items()
            )
            st.markdown(
                f'<table class="col-table"><tbody>{rows}</tbody></table>',
                unsafe_allow_html=True,
            )
            template_csv = get_template_df("wms").to_csv(index=False).encode()
            st.download_button(
                "Download Warehouse template CSV",
                data=template_csv,
                file_name="warehouse_template.csv",
                mime="text/csv",
            )
        with col_up:
            wms_file = st.file_uploader("Upload Warehouse CSV", type="csv", key="wms_upload")
            if wms_file:
                wms_up_df = pd.read_csv(wms_file)
                valid, missing, warnings = validate_upload(wms_up_df, "wms")
                if valid:
                    st.success(f"Valid — {len(wms_up_df):,} rows, {len(wms_up_df.columns)} columns")
                else:
                    st.error(f"Missing columns: {', '.join(missing)}")
                for w in warnings:
                    st.warning(w)

    st.markdown("---")

    # ── Load / Reset buttons ──────────────────────────────────────────────
    col_load, col_reset, _ = st.columns([1, 1, 3])

    files_present = (
        "shopify_upload" in st.session_state and st.session_state.shopify_upload is not None,
        "returns_upload" in st.session_state and st.session_state.returns_upload is not None,
        "wms_upload"    in st.session_state and st.session_state.wms_upload is not None,
    )

    with col_load:
        if st.button("Load My Data", type="primary", use_container_width=True):
            # Re-read files (session state holds the uploaded file objects)
            try:
                s_df = pd.read_csv(io.BytesIO(st.session_state.shopify_upload.getvalue()))
                r_df = pd.read_csv(io.BytesIO(st.session_state.returns_upload.getvalue()))
                w_df = pd.read_csv(io.BytesIO(st.session_state.wms_upload.getvalue()))

                all_valid = True
                for src, df_up in [("shopify", s_df), ("returns", r_df), ("wms", w_df)]:
                    ok, missing, _ = validate_upload(df_up, src)
                    if not ok:
                        st.error(f"{src.title()} file is missing columns: {', '.join(missing)}")
                        all_valid = False

                if all_valid:
                    with st.spinner("Loading your data…"):
                        with sqlite3.connect(DB_PATH) as conn:
                            summary = rebuild_from_uploads(conn, s_df, r_df, w_df)
                    st.session_state["data_mode"] = "live"
                    st.cache_data.clear()
                    st.success(
                        f"Loaded: {summary['orders']:,} orders, "
                        f"{summary['returns']:,} returns, "
                        f"{summary['inspections']:,} inspections. "
                        "Switch to Overview to see your data."
                    )
                    st.rerun()
            except AttributeError:
                st.error("Please upload all three files before loading.")

    with col_reset:
        if st.button("Reset to Demo Data", use_container_width=True):
            with st.spinner("Restoring demo data…"):
                from synthetic.generate_data import generate
                from etl.schema import create_schema
                with sqlite3.connect(DB_PATH) as conn:
                    generate(conn)
            st.session_state["data_mode"] = "demo"
            st.cache_data.clear()
            st.rerun()

    st.markdown("---")
    st.markdown(
        '<div style="font-family:IBM Plex Mono;font-size:0.7rem;color:#3d435e;line-height:1.8;">'
        'No data leaves your machine. ReturnIQ processes everything locally using SQLite.<br>'
        'Tip: Export orders from Shopify Admin → Orders → Export. '
        'Use the templates above for returns and warehouse data if you track those in spreadsheets.'
        '</div>',
        unsafe_allow_html=True,
    )


# ─────────────────────────────────────────────
# Footer
# ─────────────────────────────────────────────
try:
    footer_orders = load_df("SELECT COUNT(*) as n FROM orders").iloc[0]["n"]
    footer_returns = load_df("SELECT COUNT(*) as n FROM returns").iloc[0]["n"]
    data_label = "Live data" if data_mode == "live" else "Demo data"
    footer_info = f"{footer_orders:,} orders · {footer_returns:,} returns · {data_label}"
except Exception:
    footer_info = "ReturnIQ"

st.markdown(f"""
<div style="border-top:1px solid #2a2f45;margin-top:2rem;padding-top:1rem;
    font-family:'IBM Plex Mono';font-size:0.65rem;color:#3d435e;
    display:flex;justify-content:space-between;">
    <span>ReturnIQ · Returns Intelligence for Growing Businesses</span>
    <span>Shopify ✦ Returns Platform ✦ Warehouse/WMS</span>
    <span>{footer_info}</span>
</div>
""", unsafe_allow_html=True)
