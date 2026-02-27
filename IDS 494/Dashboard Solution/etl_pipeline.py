#!/usr/bin/env python
"""
etl_pipeline.py
---------------
Standalone ETL script for ReturnIQ.

Usage:
    python etl_pipeline.py --mock              # generate + load mock CSVs
    python etl_pipeline.py --pos X --returns Y --wms Z   # load real CSVs
"""

import argparse
import os
import sqlite3
import sys

import pandas as pd

# Ensure project root is on path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import DB_PATH
from etl.schema import create_schema, ensure_views
from etl.upload_handler import get_template_df, rebuild_from_uploads


def create_mock_csvs(data_dir: str) -> tuple:
    """Write template CSVs to data_dir and return their paths."""
    os.makedirs(data_dir, exist_ok=True)
    paths = {}
    for source in ("shopify", "returns", "wms"):
        path = os.path.join(data_dir, f"mock_{source}.csv")
        get_template_df(source).to_csv(path, index=False)
        paths[source] = path
        print(f"  Created {path}")
    return paths["shopify"], paths["returns"], paths["wms"]


def run_pipeline(pos_path: str, returns_path: str, wms_path: str) -> None:
    """Execute full ETL pipeline."""
    print("\n[1/4] Reading CSV files...")
    pos_df = pd.read_csv(pos_path)
    ret_df = pd.read_csv(returns_path)
    wms_df = pd.read_csv(wms_path)
    print(f"  POS: {len(pos_df)} rows, Returns: {len(ret_df)} rows, WMS: {len(wms_df)} rows")

    print("[2/4] Creating schema...")
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS _meta (key TEXT PRIMARY KEY, value TEXT)"
        )
        create_schema(conn)

    print("[3/4] Rebuilding canonical tables...")
    with sqlite3.connect(DB_PATH) as conn:
        summary = rebuild_from_uploads(conn, pos_df, ret_df, wms_df)
    print(f"  Loaded: {summary['orders']} orders, {summary['returns']} returns, "
          f"{summary['inspections']} inspections")

    print("[4/4] Creating views and computing metrics...")
    with sqlite3.connect(DB_PATH) as conn:
        ensure_views(conn)

    from analytics.metrics import match_confidence
    mc = match_confidence()
    print(f"\n  Match confidence: {mc['confidence_pct']}%")
    print(f"    Matched: {mc['matched']}/{mc['total']}")
    for source, pct in mc["per_source"].items():
        print(f"    {source}: {pct}%")

    print("\nDone. Launch dashboard with: streamlit run app.py")


def main():
    parser = argparse.ArgumentParser(description="ReturnIQ ETL Pipeline")
    parser.add_argument("--pos", help="Path to POS/Shopify orders CSV")
    parser.add_argument("--returns", help="Path to returns platform CSV")
    parser.add_argument("--wms", help="Path to WMS/inspection CSV")
    parser.add_argument("--mock", action="store_true",
                        help="Generate and use mock CSVs in data/")
    args = parser.parse_args()

    if args.mock or not (args.pos and args.returns and args.wms):
        print("Generating mock CSV templates...")
        data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
        pos_path, ret_path, wms_path = create_mock_csvs(data_dir)
    else:
        pos_path, ret_path, wms_path = args.pos, args.returns, args.wms

    run_pipeline(pos_path, ret_path, wms_path)


if __name__ == "__main__":
    main()
