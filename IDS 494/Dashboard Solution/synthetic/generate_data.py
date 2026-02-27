import os
import random
import sqlite3
import uuid
from datetime import datetime, timedelta

from config import (
    CATEGORIES,
    CHANNELS,
    DATE_END,
    DATE_START,
    GRADES,
    NUM_ORDERS,
    NUM_SKUS,
    NUM_VENDORS,
    RETURN_RATE,
    UNMATCH_RATE,
    DB_PATH,
)
from synthetic.seed_mappings import RAW_REASON_MAP

random.seed(42)


def rand_date(start: datetime, end: datetime) -> datetime:
    delta = end - start
    return start + timedelta(
        days=random.randint(0, delta.days),
        hours=random.randint(0, 23),
        minutes=random.randint(0, 59),
    )


def short_id(prefix: str, n: int = 8) -> str:
    return prefix + uuid.uuid4().hex[:n].upper()


START = datetime.strptime(DATE_START, "%Y-%m-%d")
END = datetime.strptime(DATE_END, "%Y-%m-%d")
VENDORS = [f"Vendor-{chr(65 + i)}" for i in range(NUM_VENDORS)]
HIGH_DEFECT_VENDORS = VENDORS[:3]

SKUS = []
for i in range(NUM_SKUS):
    category = CATEGORIES[i % len(CATEGORIES)]
    vendor = VENDORS[i % len(VENDORS)]
    SKUS.append(
        {
            "shopify_sku": f"SKU-{i:04d}",
            "wms_sku": f"WMS-{i:04d}",
            "internal_sku": f"INT-{i:04d}",
            "product_name": f"{category} Item {i:04d}",
            "category": category,
            "vendor": vendor,
            "is_problem": i < 10,
        }
    )

RAW_REASONS = list(RAW_REASON_MAP.keys())
CATEGORY_REASON_WEIGHTS = {
    "Apparel": ["wrong size", "too big", "too small", "doesnt fit", "not what i expected", "changed my mind"],
    "Footwear": ["wrong size", "too big", "too small", "doesnt fit", "quality issue"],
    "Electronics": ["defective product", "stopped working", "not what i expected", "broken on arrival"],
    "Home & Kitchen": ["not what i expected", "looks different", "changed my mind", "color wrong"],
    "Sports": ["wrong size", "quality issue", "changed my mind", "doesnt fit"],
    "Beauty": ["not what i expected", "looks different", "other"],
    "Toys": ["broken on arrival", "not what i expected", "changed my mind", "gifting issue"],
    "Books": ["changed my mind", "no longer needed", "ordered by mistake"],
    "Furniture": ["damaged in shipping", "package crushed", "color wrong", "not what i expected"],
    "Accessories": ["quality issue", "defective product", "not what i expected", "wrong size"],
}


def pick_reason(category: str) -> str:
    return random.choice(CATEGORY_REASON_WEIGHTS.get(category, RAW_REASONS))


def pick_disposition(grade: str, is_problem_sku: bool) -> str:
    if grade == "A":
        return "restock"
    if grade == "B":
        return random.choice(["restock", "refurbish"])
    if grade == "C":
        return "liquidate" if is_problem_sku else "refurbish"
    if grade == "D":
        return "liquidate"
    return "scrap"


def pick_grade(is_problem_sku: bool, vendor: str, reason_normalized: str) -> str:
    if is_problem_sku or vendor in HIGH_DEFECT_VENDORS:
        return random.choices(GRADES, weights=[5, 15, 25, 30, 25])[0]
    if reason_normalized == "Defect":
        return random.choices(GRADES, weights=[5, 20, 35, 25, 15])[0]
    return random.choices(GRADES, weights=[30, 35, 20, 10, 5])[0]


def pick_evidence_quality(reason_normalized: str, grade: str) -> str:
    if grade in ("C", "D", "F") and reason_normalized == "Defect":
        return "confirmed_by_inspection"
    if reason_normalized == "Defect" and random.random() < 0.6:
        return "customer_claim_only"
    return "confirmed_by_inspection" if grade in ("C", "D", "F") else "customer_claim_only"


def generate(conn: sqlite3.Connection) -> None:
    c = conn.cursor()

    for table in [
        "raw_shopify_orders",
        "raw_returns_platform",
        "raw_wms_shipments",
        "id_map_orders",
        "sku_map",
        "reason_map",
        "orders",
        "order_items",
        "returns",
        "inspections",
    ]:
        c.execute(f"DELETE FROM {table}")

    # sku_map + reason_map
    for sku in SKUS:
        c.execute(
            """
            INSERT OR REPLACE INTO sku_map
                (internal_sku, shopify_sku, wms_sku, product_name, category, vendor)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                sku["internal_sku"],
                sku["shopify_sku"],
                sku["wms_sku"],
                sku["product_name"],
                sku["category"],
                sku["vendor"],
            ),
        )

    for raw_reason, normalized in RAW_REASON_MAP.items():
        c.execute(
            "INSERT OR REPLACE INTO reason_map (raw_reason, normalized_reason) VALUES (?, ?)",
            (raw_reason, normalized),
        )

    orders = []
    for _ in range(NUM_ORDERS):
        shopify_order_id = short_id("SH")
        internal_order_id = short_id("ORD")
        wms_order_id = short_id("WMS")
        order_date = rand_date(START, END)
        channel = random.choice(CHANNELS)
        sku = random.choice(SKUS)
        qty = random.randint(1, 3)
        unit_price = round(random.uniform(15, 300), 2)
        revenue = round(unit_price * qty, 2)
        customer_id = short_id("CUST")

        c.execute(
            """
            INSERT OR REPLACE INTO raw_shopify_orders
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                shopify_order_id,
                customer_id,
                order_date.strftime("%Y-%m-%d"),
                channel,
                sku["shopify_sku"],
                qty,
                unit_price,
                revenue,
            ),
        )

        c.execute(
            """
            INSERT OR REPLACE INTO orders
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                internal_order_id,
                customer_id,
                order_date.strftime("%Y-%m-%d"),
                channel,
                revenue,
            ),
        )

        c.execute(
            """
            INSERT INTO order_items (internal_order_id, internal_sku, qty, unit_price, vendor, category)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                internal_order_id,
                sku["internal_sku"],
                qty,
                unit_price,
                sku["vendor"],
                sku["category"],
            ),
        )

        draw = random.random()
        if draw < UNMATCH_RATE:
            confidence = 0.5
            wms_order_id = None
        elif draw < (UNMATCH_RATE + 0.12):
            confidence = 0.8
        else:
            confidence = 1.0

        c.execute(
            """
            INSERT OR REPLACE INTO id_map_orders
            VALUES (?, ?, ?, ?, ?)
            """,
            (internal_order_id, shopify_order_id, None, wms_order_id, confidence),
        )

        orders.append(
            {
                "internal_order_id": internal_order_id,
                "shopify_order_id": shopify_order_id,
                "wms_order_id": wms_order_id,
                "order_date": order_date,
                "sku": sku,
                "qty": qty,
                "unit_price": unit_price,
            }
        )

    return_orders = random.sample(orders, int(NUM_ORDERS * RETURN_RATE))
    inspectors = [f"INS-{i:03d}" for i in range(10)]

    for order in return_orders:
        internal_return_id = short_id("RET")
        platform_return_id = short_id("RP")
        created_at = order["order_date"] + timedelta(days=random.randint(1, 30))
        received_at = created_at + timedelta(days=random.randint(1, 5))
        inspected_at = received_at + timedelta(days=random.randint(0, 3), hours=random.randint(1, 12))
        refund_amount = round(order["unit_price"] * order["qty"] * random.uniform(0.8, 1.0), 2)
        status = random.choices(["open", "processing", "closed"], weights=[5, 15, 80])[0]

        reason_raw = pick_reason(order["sku"]["category"])
        reason_normalized = RAW_REASON_MAP.get(reason_raw, "Other")

        c.execute(
            """
            INSERT OR REPLACE INTO raw_returns_platform
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                platform_return_id,
                order["internal_order_id"],
                created_at.isoformat(),
                received_at.isoformat(),
                status,
                refund_amount,
                reason_raw,
            ),
        )

        c.execute(
            """
            INSERT OR REPLACE INTO returns
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                internal_return_id,
                order["internal_order_id"],
                created_at.isoformat(),
                received_at.isoformat(),
                status,
                refund_amount,
            ),
        )

        grade = pick_grade(order["sku"]["is_problem"], order["sku"]["vendor"], reason_normalized)
        disposition = pick_disposition(grade, order["sku"]["is_problem"])
        defect_code = f"DEF-{random.randint(100, 999)}" if grade in ("C", "D", "F") else None

        inspection_id = short_id("INS")
        c.execute(
            """
            INSERT OR REPLACE INTO inspections
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                inspection_id,
                internal_return_id,
                order["sku"]["internal_sku"],
                grade,
                disposition,
                defect_code,
                reason_raw,
                reason_normalized,
                pick_evidence_quality(reason_normalized, grade),
                random.choice(inspectors),
                inspected_at.isoformat(),
            ),
        )

        # Raw WMS inspection rows
        if order["wms_order_id"] is not None:
            c.execute(
                """
                INSERT OR REPLACE INTO raw_wms_shipments
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order["wms_order_id"],
                    order["shopify_order_id"],
                    inspection_id,
                    order["sku"]["wms_sku"],
                    grade,
                    disposition,
                    defect_code,
                    inspected_at.isoformat(),
                    random.choice(inspectors),
                ),
            )

        # Rework scenario
        if random.random() < 0.10:
            reinspection_time = inspected_at + timedelta(hours=random.randint(2, 24))
            second_id = short_id("INS")
            second_grade = random.choice(["B", "C"])
            c.execute(
                """
                INSERT OR REPLACE INTO inspections
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    second_id,
                    internal_return_id,
                    order["sku"]["internal_sku"],
                    second_grade,
                    pick_disposition(second_grade, False),
                    None,
                    reason_raw,
                    reason_normalized,
                    "confirmed_by_inspection",
                    random.choice(inspectors),
                    reinspection_time.isoformat(),
                ),
            )

        c.execute(
            """
            UPDATE id_map_orders
            SET returns_order_ref = ?
            WHERE internal_order_id = ?
            """,
            (platform_return_id, order["internal_order_id"]),
        )

    conn.commit()


if __name__ == "__main__":
    from etl.schema import create_schema

    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    create_schema(connection)
    generate(connection)
    connection.close()
    print("Data generation complete.")
