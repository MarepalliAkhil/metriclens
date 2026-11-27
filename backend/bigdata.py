"""Vectorised generator for the two large demo dataset packs (run: python -m backend.bigdata).

  big_datasets/pack1_2025/       Jan-Dec 2025   -> upload first (Replace mode)
  big_datasets/pack2_2026/       Jan-Nov 2026   -> upload second (Append mode) and watch every KPI move

Each pack holds the six CSVs: products, customers, orders, sales, refunds, user_activity.
Pack 2 also contains a small number of deliberately dirty rows (bad amounts, missing ids,
duplicates, bad dates) so the validator has something real to reject.
"""
import os

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "big_datasets")

CATS = {"Electronics": 140, "Home & Kitchen": 85, "Fashion": 70, "Beauty": 38, "Sports": 55, "Books": 24,
        "Toys": 32, "Grocery": 18}
COUNTRIES = (["United States", "India", "United Kingdom", "Germany", "Canada", "Australia", "France", "Brazil",
              "Japan", "Singapore"], [.30, .18, .11, .09, .08, .07, .06, .04, .04, .03])
FIRST = np.array(["Aarav", "Olivia", "Liam", "Sofia", "Noah", "Emma", "Arjun", "Mia", "Lucas", "Ava", "Ethan", "Isha",
                  "Mason", "Zara", "Leo", "Priya", "Jack", "Chloe", "Ravi", "Hannah", "Oscar", "Meera", "Daniel", "Lena"])
LAST = np.array(["Sharma", "Smith", "Johnson", "Garcia", "Muller", "Patel", "Brown", "Wilson", "Taylor", "Martin", "Khan",
                 "Nguyen", "Davies", "Rossi", "Silva", "Tanaka", "Singh", "Lopez", "Clarke", "Walker", "Reddy", "Evans"])
SEASON = np.array([.88, .9, 1.0, 1.0, 1.02, .98, .95, 1.0, 1.05, 1.1, 1.4, 1.45])


def products(rng):
    rows, pid = [], 1
    for cat, base in CATS.items():
        for k in range(25):
            rows.append((f"P{pid:04d}", f"{cat.split()[0]} Item {k + 1:02d}", cat, round(float(base * rng.uniform(.5, 1.9)), 2)))
            pid += 1
    return pd.DataFrame(rows, columns=["product_id", "product_name", "category", "price"])


def period(rng, start, end, cust_offset, n_new_cust, existing, prods, oid0, rid0, growth, base=260):
    days = pd.date_range(start, end, freq="D")
    n_days = len(days)
    # customers registered in this period
    reg = days[np.sort(rng.integers(0, n_days, n_new_cust))]
    cust = pd.DataFrame({"customer_id": [f"C{cust_offset + i + 1:06d}" for i in range(n_new_cust)],
                         "name": [f"{a} {b}" for a, b in zip(rng.choice(FIRST, n_new_cust), rng.choice(LAST, n_new_cust))],
                         "registration_date": reg.strftime("%Y-%m-%d"),
                         "country": rng.choice(COUNTRIES[0], n_new_cust, p=COUNTRIES[1])})
    pool_ids = np.concatenate([existing["customer_id"].values, cust["customer_id"].values]) if len(existing) else cust["customer_id"].values
    pool_reg = np.concatenate([pd.to_datetime(existing["registration_date"]).values, reg.values]) if len(existing) else reg.values

    # orders per day
    t = np.arange(n_days) / n_days
    lam = base * (1 + growth * t) * SEASON[days.month - 1] * np.where(days.weekday >= 5, 1.15, 1.0)
    per_day = rng.poisson(lam)
    o_day = np.repeat(np.arange(n_days), per_day)
    n_o = len(o_day)
    o_date = days[o_day]
    # pick a customer registered on/before the order date (skewed towards loyal customers)
    order = np.argsort(pool_reg)
    sorted_reg = pool_reg[order]
    avail = np.searchsorted(sorted_reg, o_date.values, side="right")
    avail = np.maximum(avail, 1)
    pick = np.minimum((rng.beta(.8, 1.4, n_o) * avail).astype(int), avail - 1)
    o_cust = pool_ids[order][pick]
    status = rng.choice(["completed", "cancelled", "returned", "pending"], n_o, p=[.80, .08, .07, .05])
    status[(o_date < pd.Timestamp(end) - pd.Timedelta(days=6)) & (status == "pending")] = "completed"
    o_ids = np.array([f"O{oid0 + i:07d}" for i in range(n_o)])
    orders = pd.DataFrame({"order_id": o_ids, "customer_id": o_cust, "order_status": status,
                           "order_date": o_date.strftime("%Y-%m-%d")})

    # sales lines
    lines = rng.choice([1, 2, 3], n_o, p=[.70, .22, .08])
    li = np.repeat(np.arange(n_o), lines)
    p_idx = rng.integers(0, len(prods), len(li))
    qty = rng.choice([1, 1, 1, 2, 3], len(li))
    amt = np.round(prods["price"].values[p_idx] * qty * rng.uniform(.9, 1.0, len(li)), 2)
    sales = pd.DataFrame({"order_id": o_ids[li], "product_id": prods["product_id"].values[p_idx],
                          "customer_id": o_cust[li], "amount": amt, "date": orders["order_date"].values[li]})

    # refunds
    tot = pd.Series(amt).groupby(li).sum().values
    ref_mask = (status == "returned") | ((status == "completed") & (rng.random(n_o) < .02))
    ridx = np.where(ref_mask)[0]
    frac = np.where((status[ridx] == "returned") & (rng.random(len(ridx)) < .6), 1.0, rng.uniform(.25, .9, len(ridx)))
    rdate = o_date[ridx] + pd.to_timedelta(rng.integers(3, 22, len(ridx)), unit="D")
    keep = rdate <= pd.Timestamp(end)
    ridx, frac, rdate = ridx[keep], frac[keep], rdate[keep]
    refunds = pd.DataFrame({"refund_id": [f"R{rid0 + i:07d}" for i in range(len(ridx))], "order_id": o_ids[ridx],
                            "refund_amount": np.round(tot[ridx] * frac, 2), "refund_date": rdate.strftime("%Y-%m-%d")})

    # user activity: shopping sessions + browsing traffic (customers and guests)
    ev_n = 3 + rng.integers(0, 3, n_o)
    ai = np.repeat(np.arange(n_o), ev_n)
    seq = np.concatenate([np.arange(k) for k in ev_n])
    ev = np.where(seq == 0, "login", np.where(seq == ev_n[ai] - 1, "add_to_cart", "page_view"))
    act = pd.DataFrame({"user_id": o_cust[ai], "activity_date": orders["order_date"].values[ai], "event_type": ev})
    buy = orders[status != "cancelled"]
    purch = pd.DataFrame({"user_id": buy["customer_id"].values, "activity_date": buy["order_date"].values, "event_type": "purchase"})
    n_b = int(n_o * 2.2)
    b_day = rng.integers(0, n_days, n_b)
    guest = rng.random(n_b) < .55
    b_user = np.where(guest, np.char.add("G", rng.integers(1, 40000, n_b).astype(str)), pool_ids[rng.integers(0, len(pool_ids), n_b)])
    browse = pd.DataFrame({"user_id": b_user, "activity_date": days[b_day].strftime("%Y-%m-%d"),
                           "event_type": rng.choice(["page_view", "page_view", "login", "add_to_cart"], n_b)})
    activity = pd.concat([act, purch, browse], ignore_index=True).sort_values("activity_date", kind="stable")
    return cust, orders, sales, refunds, activity


def main(seed=7):
    rng = np.random.default_rng(seed)
    prods = products(rng)
    empty = pd.DataFrame(columns=["customer_id", "registration_date"])
    c1, o1, s1, r1, a1 = period(rng, "2025-01-01", "2025-12-31", 0, 26000, empty, prods, 1, 1, growth=.6)
    c2, o2, s2, r2, a2 = period(rng, "2026-01-01", "2026-11-25", 26000, 22000, c1, prods, len(o1) + 1, len(r1) + 1, growth=.3, base=260 * 1.6)
    # dirty rows in pack 2 so validation has real work to do
    s2 = pd.concat([s2, s2.sample(40, random_state=1)], ignore_index=True)              # exact duplicates
    bad = s2.sample(15, random_state=2).copy(); bad["amount"] = "N/A"
    noid = s2.sample(8, random_state=3).copy(); noid["customer_id"] = np.nan
    neg = s2.sample(6, random_state=4).copy(); neg["amount"] = -19.99
    s2 = pd.concat([s2, bad, noid, neg], ignore_index=True).sample(frac=1, random_state=5)
    o2 = o2.copy(); o2.loc[o2.sample(12, random_state=6).index, "order_date"] = "unknown"
    for name, frames in {"pack1_2025": (prods, c1, o1, s1, r1, a1), "pack2_2026": (prods, c2, o2, s2, r2, a2)}.items():
        d = os.path.join(OUT, name)
        os.makedirs(d, exist_ok=True)
        for fn, df in zip(["products", "customers", "orders", "sales", "refunds", "user_activity"], frames):
            df.to_csv(os.path.join(d, f"{fn}.csv"), index=False)
        print(name, {fn: len(df) for fn, df in zip(["products", "customers", "orders", "sales", "refunds", "user_activity"], frames)})


if __name__ == "__main__":
    main()
