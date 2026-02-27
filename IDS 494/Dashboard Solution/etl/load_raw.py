import json
import sqlite3
from pathlib import Path

import pandas as pd


def _read_export(path: str) -> pd.DataFrame:
    p = Path(path)
    if p.suffix.lower() == ".csv":
        return pd.read_csv(p)
    if p.suffix.lower() == ".json":
        with p.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return pd.DataFrame(data)
    raise ValueError(f"Unsupported export format: {p.suffix}")


def load_raw_exports(
    conn: sqlite3.Connection,
    shopify_path: str,
    returns_path: str,
    wms_path: str,
) -> None:
    shopify_df = _read_export(shopify_path)
    returns_df = _read_export(returns_path)
    wms_df = _read_export(wms_path)

    shopify_df.to_sql("raw_shopify_orders", conn, if_exists="append", index=False)
    returns_df.to_sql("raw_returns_platform", conn, if_exists="append", index=False)
    wms_df.to_sql("raw_wms_shipments", conn, if_exists="append", index=False)

