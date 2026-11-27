"""Deterministic generator for the six sample datasets (run: python -m backend.sampledata).

One continuous history (2025-01-01 .. 2026-11-25) is generated and split into:
  sample_data/base/             history up to 2026-10-31   (loaded on first start)
  sample_data/batch_nov_2026/   Nov 2026 increment          (upload in APPEND mode to watch dashboards update)
  sample_data/invalid/          deliberately broken files   (negative-testing the validator)
Base data contains intentional quality issues (a few missing countries, duplicated customer rows,
refunds pointing at unknown orders). The Nov batch also contains bad rows the validator must reject.
"""
import os
from datetime import date, timedelta

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "sample_data")
START, SPLIT, END = date(2025, 1, 1), date(2026, 10, 31), date(2026, 11, 25)

CATEGORIES = {
    "Electronics": (["Wireless Earbuds", "4K Monitor", "Smart Speaker", "Power Bank", "Mechanical Keyboard",
                     "Webcam HD", "Fitness Tracker", "Bluetooth Speaker", "USB-C Hub", "Gaming Mouse"], 140, .6),
    "Home & Kitchen": (["Air Fryer", "Espresso Maker", "Cookware Set", "Robot Vacuum", "Blender Pro", "Knife Set",
                        "Duvet Cover", "Desk Lamp", "Storage Bins", "Electric Kettle"], 85, .55),
    "Fashion": (["Running Shoes", "Denim Jacket", "Wool Sweater", "Leather Wallet", "Sunglasses", "Backpack",
                 "Trench Coat", "Cotton Tee 3-pack", "Silk Scarf", "Sneakers Classic"], 70, .5),
    "Beauty": (["Vitamin C Serum", "Hydrating Cream", "Matte Lipstick Set", "Hair Dryer Pro", "Perfume 50ml",
                "Sunscreen SPF50", "Face Mask Pack", "Makeup Brush Set", "Shampoo Bundle", "Beard Trimmer"], 38, .45),
    "Sports": (["Yoga Mat", "Dumbbell Set", "Trekking Poles", "Cycling Helmet", "Water Bottle", "Resistance Bands",
                "Tennis Racket", "Camping Tent", "Swim Goggles", "Football"], 55, .5),
    "Books": (["Data Science Handbook", "Mystery Box Set", "Cooking Classics", "Business Strategy", "Kids Stories",
               "Travel Atlas", "Python Cookbook", "Poetry Anthology", "History of Art", "Sci-Fi Omnibus"], 24, .35),
}
COUNTRIES = (["United States", "India", "United Kingdom", "Germany", "Canada", "Australia", "France", "Brazil", "Japan"],
             [.34, .16, .12, .09, .08, .07, .06, .04, .04])
FIRST = ["Aarav", "Olivia", "Liam", "Sofia", "Noah", "Emma", "Arjun", "Mia", "Lucas", "Ava", "Ethan", "Isha", "Mason",
         "Zara", "Leo", "Priya", "Jack", "Chloe", "Ravi", "Hannah", "Oscar", "Meera", "Daniel", "Lena", "Kai", "Nora"]
LAST = ["Sharma", "Smith", "Johnson", "Garcia", "Müller", "Patel", "Brown", "Wilson", "Taylor", "Martin", "Khan",
        "Nguyen", "Davies", "Rossi", "Silva", "Tanaka", "Singh", "Lopez", "Clarke", "Walker", "Reddy", "Evans"]


def generate(seed=42):
    rng = np.random.default_rng(seed)
    days = [START + timedelta(d) for d in range((END - START).days + 1)]
    n_days = len(days)

    # products
    prod = []
    pid = 1
    for cat, (names, base, _) in CATEGORIES.items():
        for nm in names:
            prod.append(dict(product_id=f"P{pid:03d}", product_name=nm, category=cat,
                             price=round(float(base * rng.uniform(.55, 1.8)), 2)))
            pid += 1
    products = pd.DataFrame(prod)
    products.loc[[11, 40], "price"] = np.nan                      # intentional missing prices

    # customers (registered across the period, plus a pre-existing base)
    n_cust = 1700
    reg_offsets = np.concatenate([rng.integers(-200, 0, 420), np.sort(rng.integers(0, n_days, n_cust - 420))])
    reg = [START + timedelta(int(o)) for o in reg_offsets]
    cust = pd.DataFrame({
        "customer_id": [f"C{idx + 1:05d}" for idx in range(n_cust)],
        "name": [f"{rng.choice(FIRST)} {rng.choice(LAST)}" for _ in range(n_cust)],
        "registration_date": [d.isoformat() for d in reg],
        "country": rng.choice(COUNTRIES[0], n_cust, p=COUNTRIES[1]),
    })
    cust.loc[rng.choice(n_cust, 26, replace=False), "country"] = np.nan        # missing country
    reg_arr = np.array(reg, dtype="datetime64[D]")
    order_idx = np.argsort(reg_arr)

    orders, sales, refunds, activity = [], [], [], []
    oid, rid = 1, 1
    guests = [f"G{g:04d}" for g in range(1, 501)]
    for i, d in enumerate(days):
        t = i / n_days
        season = {1: .88, 2: .9, 3: 1.0, 4: 1.0, 5: 1.02, 6: .98, 7: .95, 8: 1.0, 9: 1.05, 10: 1.1, 11: 1.4, 12: 1.45}[d.month]
        wk = 1.15 if d.weekday() >= 5 else 1.0
        lam = 9.5 * (1 + 1.1 * t) * season * wk
        n = int(rng.poisson(lam))
        registered = order_idx[reg_arr[order_idx] <= np.datetime64(d)]
        if len(registered) == 0:
            continue
        for _ in range(n):
            c = cust.iloc[int(registered[min(int(rng.beta(.8, 1.3) * len(registered)), len(registered) - 1)])]
            order_id = f"O{oid:06d}"
            oid += 1
            status = rng.choice(["completed", "cancelled", "returned", "pending"], p=[.80, .08, .07, .05])
            if (END - d).days > 6 and status == "pending":
                status = "completed"
            orders.append((order_id, c.customer_id, status, d.isoformat()))
            n_lines = int(rng.choice([1, 2, 3], p=[.72, .21, .07]))
            total = 0.0
            for p in rng.choice(len(products), n_lines, replace=False):
                qty = int(rng.choice([1, 1, 1, 2, 3]))
                amt = round(float(products.iloc[p].price if not np.isnan(products.iloc[p].price) else 40)
                            * qty * rng.uniform(.9, 1.0), 2)
                total += amt
                sales.append((order_id, products.iloc[p].product_id, c.customer_id, amt, d.isoformat()))
            if status == "returned" or (status == "completed" and rng.random() < .02):
                frac = 1.0 if status == "returned" and rng.random() < .6 else float(rng.uniform(.25, .9))
                rd = d + timedelta(int(rng.integers(3, 22)))
                if rd <= END:
                    refunds.append((f"R{rid:06d}", order_id, round(total * frac, 2), rd.isoformat()))
                    rid += 1
            # user activity around the order
            activity.append((c.customer_id, d.isoformat(), "login"))
            for _e in range(int(rng.integers(1, 4))):
                activity.append((c.customer_id, d.isoformat(), "page_view"))
            activity.append((c.customer_id, d.isoformat(), "add_to_cart"))
            if status != "cancelled":
                activity.append((c.customer_id, d.isoformat(), "purchase"))
        # browsing-only traffic
        for _ in range(int(rng.poisson(14 * (1 + t) * season))):
            u = (guests[int(rng.integers(0, len(guests)))] if rng.random() < .55
                 else cust.iloc[int(registered[int(rng.integers(0, len(registered)))])].customer_id)
            activity.append((u, d.isoformat(), str(rng.choice(["page_view", "page_view", "login", "add_to_cart"]))))

    orders_df = pd.DataFrame(orders, columns=["order_id", "customer_id", "order_status", "order_date"])
    sales_df = pd.DataFrame(sales, columns=["order_id", "product_id", "customer_id", "amount", "date"])
    ref_df = pd.DataFrame(refunds, columns=["refund_id", "order_id", "refund_amount", "refund_date"])
    act_df = pd.DataFrame(activity, columns=["user_id", "activity_date", "event_type"])
    return dict(products=products, customers=cust, orders=orders_df, sales=sales_df, refunds=ref_df,
                user_activity=act_df)


def _split(df, col, upper_inclusive):
    return df[df[col] <= upper_inclusive.isoformat()], df[df[col] > upper_inclusive.isoformat()]


def write_all(seed=42):
    d = generate(seed)
    rng = np.random.default_rng(seed + 1)
    base, batch, bad = (os.path.join(OUT, x) for x in ("base", "batch_nov_2026", "invalid"))
    for p in (base, batch, bad):
        os.makedirs(p, exist_ok=True)
    datecol = {"sales": "date", "orders": "order_date", "customers": "registration_date",
               "refunds": "refund_date", "user_activity": "activity_date"}
    for name, df in d.items():
        if name == "products":
            df.to_csv(os.path.join(base, "products.csv"), index=False)
            continue
        b, n = _split(df, datecol[name], SPLIT)
        if name == "customers":                           # intentional duplicate customer rows in base
            b = pd.concat([b, b.sample(6, random_state=3)], ignore_index=True)
        if name == "refunds":                             # refunds for orders that do not exist
            b = pd.concat([b, pd.DataFrame([("R990001", "O999001", 54.2, "2026-02-03"),
                                            ("R990002", "O999002", 19.99, "2026-05-17"),
                                            ("R990003", "O999003", 120.0, "2026-09-09")], columns=b.columns)],
                          ignore_index=True)
        if name == "sales":                               # dirty rows in the November increment
            dup = n.sample(12, random_state=5)
            junk = n.sample(5, random_state=6).copy(); junk["amount"] = "N/A"
            nocust = n.sample(3, random_state=7).copy(); nocust["customer_id"] = np.nan
            neg = n.sample(2, random_state=8).copy(); neg["amount"] = -25
            n = pd.concat([n, dup, junk, nocust, neg], ignore_index=True).sample(frac=1, random_state=9)
        b.to_csv(os.path.join(base, f"{name}.csv"), index=False)
        n.to_csv(os.path.join(batch, f"{name}.csv"), index=False)
    d["products"].to_csv(os.path.join(batch, "products.csv"), index=False)      # unchanged reference data

    d["sales"].drop(columns=["amount"]).head(50).to_csv(os.path.join(bad, "sales_missing_amount_column.csv"), index=False)
    with open(os.path.join(bad, "empty.csv"), "w") as f:
        f.write("")
    with open(os.path.join(bad, "not_a_csv.csv"), "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + os.urandom(200))
    o = d["orders"].head(40).copy()
    o.loc[o.index[:6], "order_date"] = "not-a-date"
    o.to_csv(os.path.join(bad, "orders_bad_dates.csv"), index=False)
    return {k: len(v) for k, v in d.items()}


if __name__ == "__main__":
    print(write_all())
