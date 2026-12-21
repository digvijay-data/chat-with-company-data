"""Build the demo company database: Nimbus Retail Pvt Ltd (a fictional FMCG distributor).

The data is synthetic but shaped like a real Indian distributor's books: four regions, five
categories, three channels, GST invoices with payment delays, department expenses, payroll and
quarterly sales targets. A fixed seed makes every build identical, so evaluation answers never move.

Run: python -m datadesk.data.seed
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

REGIONS = {
    "North": ["Delhi", "Lucknow", "Jaipur", "Chandigarh"],
    "South": ["Bengaluru", "Chennai", "Hyderabad", "Kochi"],
    "East": ["Kolkata", "Bhubaneswar", "Patna", "Guwahati"],
    "West": ["Mumbai", "Pune", "Ahmedabad", "Indore"],
}
STATES = {
    "Delhi": "Delhi",
    "Lucknow": "Uttar Pradesh",
    "Jaipur": "Rajasthan",
    "Chandigarh": "Punjab",
    "Bengaluru": "Karnataka",
    "Chennai": "Tamil Nadu",
    "Hyderabad": "Telangana",
    "Kochi": "Kerala",
    "Kolkata": "West Bengal",
    "Bhubaneswar": "Odisha",
    "Patna": "Bihar",
    "Guwahati": "Assam",
    "Mumbai": "Maharashtra",
    "Pune": "Maharashtra",
    "Ahmedabad": "Gujarat",
    "Indore": "Madhya Pradesh",
}
CATEGORIES = {
    # category: (products, price range in Rs, gross margin, GST rate)
    "Beverages": (
        [
            "Mango Nectar 1L",
            "Masala Chaas 200ml",
            "Cold Coffee 180ml",
            "Lemon Fizz 600ml",
            "Coconut Water 200ml",
            "Green Tea 100 bags",
            "Filter Coffee 500g",
            "Rose Sharbat 750ml",
            "Jaljeera Mix 100g",
            "Energy Drink 250ml",
            "Kokum Juice 1L",
            "Badam Milk 180ml",
        ],
        (25, 420),
        0.31,
        0.12,
    ),
    "Snacks": (
        [
            "Aloo Bhujia 400g",
            "Masala Peanuts 200g",
            "Ragi Chips 90g",
            "Khakhra Methi 200g",
            "Banana Chips 150g",
            "Roasted Makhana 80g",
            "Moong Dal 200g",
            "Chakli 250g",
            "Protein Bar 40g",
            "Nachos Salsa 150g",
            "Murukku 200g",
            "Trail Mix 250g",
        ],
        (20, 260),
        0.36,
        0.12,
    ),
    "Personal Care": (
        [
            "Neem Face Wash 100ml",
            "Herbal Shampoo 340ml",
            "Sandal Soap 4x100g",
            "Aloe Gel 150g",
            "Coconut Hair Oil 500ml",
            "Toothpaste Clove 150g",
            "Sunscreen SPF50 50ml",
            "Hand Wash Refill 750ml",
            "Body Lotion 400ml",
            "Beard Oil 30ml",
            "Kajal Stick",
            "Talc 300g",
        ],
        (45, 520),
        0.42,
        0.18,
    ),
    "Home Care": (
        [
            "Floor Cleaner 1L",
            "Dishwash Gel 750ml",
            "Detergent 2kg",
            "Toilet Cleaner 500ml",
            "Glass Cleaner 500ml",
            "Agarbatti 120 sticks",
            "Mosquito Coil 10pc",
            "Air Freshener 220ml",
            "Fabric Softener 860ml",
            "Scrub Pads 3pc",
            "Garbage Bags 30pc",
            "Camphor 100g",
        ],
        (30, 480),
        0.33,
        0.18,
    ),
    "Staples": (
        [
            "Basmati Rice 5kg",
            "Toor Dal 1kg",
            "Atta 10kg",
            "Mustard Oil 1L",
            "Ghee 1L",
            "Sugar 5kg",
            "Rock Salt 1kg",
            "Poha 1kg",
            "Besan 1kg",
            "Jaggery 1kg",
            "Sooji 1kg",
            "Rajma 1kg",
        ],
        (55, 900),
        0.18,
        0.05,
    ),
}
CHANNELS = ["General Trade", "Modern Trade", "E-commerce"]
SEGMENTS = ["Kirana Distributor", "Retail Chain", "Online Marketplace", "HoReCa"]
DEPARTMENTS = {
    # department: (headcount, salary band in Rs per year)
    "Sales": (42, (420_000, 1_800_000)),
    "Operations": (28, (360_000, 1_400_000)),
    "Finance": (14, (600_000, 2_200_000)),
    "HR": (8, (500_000, 1_600_000)),
    "Marketing": (12, (550_000, 2_000_000)),
    "Technology": (16, (900_000, 3_200_000)),
}
EXPENSE_CATEGORIES = {
    "Sales": ["Travel", "Trade Promotion", "Client Entertainment", "Fuel"],
    "Operations": ["Warehouse Rent", "Freight", "Packaging", "Fuel"],
    "Finance": ["Audit Fees", "Bank Charges", "Software"],
    "HR": ["Recruitment", "Training", "Employee Welfare"],
    "Marketing": ["Digital Ads", "Influencer", "Events", "Print"],
    "Technology": ["Cloud", "Software", "Hardware"],
}
VENDORS = [
    "BlueDart Logistics",
    "Zenith Packaging",
    "CloudNine Hosting",
    "Metro Travels",
    "Sharma & Co Chartered Accountants",
    "PixelPeak Media",
    "TalentBridge Search",
    "Rapid Freight Movers",
    "OfficeKart Supplies",
    "Skyline Events",
]
FIRST = [
    "Aarav",
    "Vivaan",
    "Aditya",
    "Ishaan",
    "Kabir",
    "Arjun",
    "Rohan",
    "Karan",
    "Siddharth",
    "Yash",
    "Ananya",
    "Diya",
    "Isha",
    "Kavya",
    "Meera",
    "Neha",
    "Priya",
    "Riya",
    "Sneha",
    "Tanvi",
    "Farhan",
    "Imran",
    "Zoya",
    "Sana",
    "Harpreet",
    "Gurleen",
    "Joseph",
    "Maria",
    "Lakshmi",
    "Venkat",
]
LAST = [
    "Sharma",
    "Verma",
    "Iyer",
    "Nair",
    "Reddy",
    "Patel",
    "Shah",
    "Gupta",
    "Mehta",
    "Khan",
    "Singh",
    "Das",
    "Banerjee",
    "Kulkarni",
    "Joshi",
    "Menon",
    "Rao",
    "Chauhan",
    "Bose",
    "Fernandes",
]
STORE_WORDS = [
    "Bazaar",
    "Mart",
    "Traders",
    "Stores",
    "Distributors",
    "Retail",
    "SuperMart",
    "Agencies",
    "Fresh",
    "Kirana House",
]

START, END = date(2024, 1, 1), date(2025, 12, 31)


def _name(rng: np.random.Generator) -> str:
    return f"{rng.choice(FIRST)} {rng.choice(LAST)}"


def build_frames(seed: int = 42) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)

    # products
    rows = []
    pid = 1
    for cat, (names, (lo, hi), margin, gst) in CATEGORIES.items():
        for n in names:
            price = round(float(rng.uniform(lo, hi)), 0)
            m = float(np.clip(rng.normal(margin, 0.04), 0.08, 0.6))
            rows.append(
                {
                    "product_id": pid,
                    "sku": f"NR-{cat[:2].upper()}-{pid:03d}",
                    "product_name": n,
                    "category": cat,
                    "unit_price": price,
                    "unit_cost": round(price * (1 - m), 2),
                    "gst_rate": gst,
                    "launched_on": START - timedelta(days=int(rng.integers(30, 900))),
                }
            )
            pid += 1
    products = pd.DataFrame(rows)

    # employees
    rows = []
    eid = 1001
    for dept, (count, (lo, hi)) in DEPARTMENTS.items():
        for i in range(count):
            region = "All" if dept not in ("Sales", "Operations") else list(REGIONS)[i % 4]
            senior = i < max(2, count // 6)
            title = {
                "Sales": "Regional Sales Manager"
                if senior
                else ("Key Account Manager" if i % 3 == 0 else "Sales Executive"),
                "Operations": "Warehouse Manager" if senior else "Logistics Executive",
                "Finance": "Finance Manager" if senior else "Accounts Executive",
                "HR": "HR Business Partner" if senior else "HR Executive",
                "Marketing": "Brand Manager" if senior else "Marketing Executive",
                "Technology": "Engineering Manager" if senior else "Software Engineer",
            }[dept]
            salary = (
                float(rng.uniform(lo + (hi - lo) * 0.55, hi))
                if senior
                else float(rng.uniform(lo, lo + (hi - lo) * 0.6))
            )
            name = _name(rng)
            rows.append(
                {
                    "employee_id": eid,
                    "full_name": name,
                    "department": dept,
                    "title": title,
                    "region": region,
                    "hire_date": date(2016, 1, 1) + timedelta(days=int(rng.integers(0, 3500))),
                    "annual_salary": round(salary, -3),
                    "email": f"{name.split()[0].lower()}.{name.split()[1].lower()}{eid % 100}@nimbusretail.example",
                    "phone": f"+91 9{rng.integers(100000000, 999999999)}",
                    "pan": "".join(rng.choice(list("ABCDEFGHJKLMNPQRSTUVWXYZ"), 5))
                    + f"{rng.integers(1000, 9999)}{rng.choice(list('ABCDEFGHJK'))}",
                    "status": "Active" if rng.random() > 0.06 else "Exited",
                }
            )
            eid += 1
    employees = pd.DataFrame(rows)

    # customers (each owned by a sales employee in the same region)
    sales_staff = employees[(employees.department == "Sales")]
    rows = []
    for cid in range(1, 241):
        region = list(REGIONS)[cid % 4]
        city = str(rng.choice(REGIONS[region]))
        seg = str(rng.choice(SEGMENTS, p=[0.45, 0.25, 0.15, 0.15]))
        owner = sales_staff[sales_staff.region == region].sample(1, random_state=int(rng.integers(1e9))).iloc[0]
        rows.append(
            {
                "customer_id": cid,
                "customer_name": f"{rng.choice(LAST)} {rng.choice(STORE_WORDS)} {city}",
                "city": city,
                "state": STATES[city],
                "region": region,
                "segment": seg,
                "account_manager_id": int(owner.employee_id),
                "credit_days": int(rng.choice([15, 30, 45, 60], p=[0.2, 0.45, 0.25, 0.1])),
                "onboarded_on": START - timedelta(days=int(rng.integers(0, 1200))),
            }
        )
    customers = pd.DataFrame(rows)
    customers["customer_name"] = customers["customer_name"] + " #" + customers["customer_id"].astype(str)

    # orders: monthly seasonality, e-commerce growth, a West slowdown in Q3 2025
    rows = []
    oid = 500001
    n_days = (END - START).days + 1
    prod_arr = products.to_dict("records")
    cust_arr = customers.to_dict("records")
    for d in range(n_days):
        day = START + timedelta(days=d)
        season = 1.0 + 0.18 * np.sin((day.month - 3) / 12 * 2 * np.pi) + (0.25 if day.month in (10, 11) else 0)
        growth = 1.0 + 0.22 * (d / n_days)
        n = rng.poisson(14 * season * growth)
        for _ in range(n):
            c = cust_arr[int(rng.integers(len(cust_arr)))]
            if c["region"] == "West" and date(2025, 7, 1) <= day <= date(2025, 9, 30) and rng.random() < 0.35:
                continue
            p = prod_arr[int(rng.integers(len(prod_arr)))]
            ecom_share = 0.10 + 0.20 * (d / n_days)
            channel = str(rng.choice(CHANNELS, p=[0.62 - ecom_share / 2, 0.38 - ecom_share / 2, ecom_share]))
            qty = int(max(1, rng.gamma(2.2, 18 if c["segment"] == "Kirana Distributor" else 9)))
            disc = float(rng.choice([0, 0, 0.02, 0.05, 0.08, 0.12]))
            if p["category"] == "Personal Care" and day >= date(2025, 4, 1):
                disc = min(0.2, disc + 0.05)  # heavier promotions on Personal Care in FY26
            status = str(
                rng.choice(
                    ["Delivered", "Delivered", "Delivered", "Delivered", "Returned", "Cancelled"],
                    p=[0.3, 0.3, 0.2, 0.15, 0.03, 0.02],
                )
            )
            revenue = round(qty * p["unit_price"] * (1 - disc), 2)
            rows.append(
                {
                    "order_id": oid,
                    "order_date": day,
                    "customer_id": c["customer_id"],
                    "product_id": p["product_id"],
                    "region": c["region"],
                    "channel": channel,
                    "quantity": qty,
                    "unit_price": p["unit_price"],
                    "discount_pct": disc,
                    "net_revenue": revenue if status != "Cancelled" else 0.0,
                    "cogs": round(qty * p["unit_cost"], 2) if status != "Cancelled" else 0.0,
                    "status": status,
                }
            )
            oid += 1
    orders = pd.DataFrame(rows)

    # invoices: one per delivered/returned order, with payment behaviour by segment
    rows = []
    gst_by_pid = dict(zip(products.product_id, products.gst_rate, strict=False))
    credit_by_cid = dict(zip(customers.customer_id, customers.credit_days, strict=False))
    seg_by_cid = dict(zip(customers.customer_id, customers.segment, strict=False))
    as_of = date(2025, 12, 31)
    inv = 1
    for o in orders[orders.status != "Cancelled"].itertuples(index=False):
        inv_date = o.order_date + timedelta(days=int(rng.integers(0, 3)))
        due = inv_date + timedelta(days=credit_by_cid[o.customer_id])
        taxable = o.net_revenue
        gst_amt = round(taxable * gst_by_pid[o.product_id], 2)
        late_bias = {"Kirana Distributor": 14, "Retail Chain": 22, "Online Marketplace": 6, "HoReCa": 30}[
            seg_by_cid[o.customer_id]
        ]
        pay_lag = int(rng.gamma(2.0, late_bias / 2)) - 8
        paid = due + timedelta(days=pay_lag)
        if o.status == "Returned":
            status, paid_on = "Credit Note", None
        elif paid <= as_of:
            status, paid_on = "Paid", paid
        else:
            status, paid_on = ("Overdue" if due < as_of else "Open"), None
        rows.append(
            {
                "invoice_id": f"INV-{inv_date.year}-{inv:06d}",
                "order_id": o.order_id,
                "customer_id": o.customer_id,
                "invoice_date": inv_date,
                "due_date": due,
                "taxable_value": taxable,
                "gst_amount": gst_amt,
                "total_amount": round(taxable + gst_amt, 2),
                "status": status,
                "paid_date": paid_on,
            }
        )
        inv += 1
    invoices = pd.DataFrame(rows)

    # expenses
    rows = []
    approvers = employees[employees.title.str.contains("Manager|Partner")].employee_id.tolist()
    xid = 1
    for m in pd.period_range("2024-01", "2025-12", freq="M"):
        for dept, cats in EXPENSE_CATEGORIES.items():
            for _ in range(int(rng.integers(3, 8))):
                cat = str(rng.choice(cats))
                base = {
                    "Warehouse Rent": 350_000,
                    "Trade Promotion": 180_000,
                    "Digital Ads": 140_000,
                    "Cloud": 90_000,
                    "Freight": 120_000,
                    "Audit Fees": 75_000,
                }.get(cat, 25_000)
                amt = float(rng.lognormal(np.log(base), 0.35))
                if dept == "Marketing" and m.year == 2025 and m.quarter == 4:
                    amt *= 1.4  # festive campaign push
                rows.append(
                    {
                        "expense_id": xid,
                        "expense_date": (m.start_time + pd.Timedelta(days=int(rng.integers(0, 27)))).date(),
                        "department": dept,
                        "category": cat,
                        "vendor": str(rng.choice(VENDORS)),
                        "amount": round(amt, 2),
                        "approved_by": int(rng.choice(approvers)),
                    }
                )
                xid += 1
    expenses = pd.DataFrame(rows)

    # quarterly sales targets per region (set 8% above the previous year's actuals, rounded)
    o = orders.copy()
    o["q"] = pd.to_datetime(o.order_date).dt.to_period("Q")
    actual = o.groupby(["region", "q"]).net_revenue.sum()
    rows = []
    for region in REGIONS:
        for q in pd.period_range("2024Q1", "2025Q4", freq="Q"):
            base = actual.get((region, q - 4), actual.get((region, q)) * 0.93)
            rows.append(
                {"region": region, "quarter": f"{q.year}-Q{q.quarter}", "target_revenue": round(float(base) * 1.08, -4)}
            )
    sales_targets = pd.DataFrame(rows)

    return {
        "products": products,
        "customers": customers,
        "orders": orders,
        "invoices": invoices,
        "expenses": expenses,
        "employees": employees,
        "sales_targets": sales_targets,
    }


TABLE_COMMENTS = {
    "products": "Product catalogue: one row per SKU with list price, unit cost and GST rate.",
    "customers": "B2B customers (retailers, distributors, marketplaces, HoReCa) with region and account manager.",
    "orders": "One row per order line. net_revenue is after discount and excludes GST; 0 when cancelled.",
    "invoices": "GST invoices raised for orders. status: Paid, Open, Overdue or Credit Note.",
    "expenses": "Operating expenses booked by department and category.",
    "employees": "Employee master with payroll and personal identifiers (restricted).",
    "sales_targets": "Quarterly revenue targets per sales region.",
}


def build_database(path: Path, seed: int = 42) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    frames = build_frames(seed)
    con = duckdb.connect(str(tmp))
    for name, df in frames.items():
        con.register("_df", df)
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM _df")
        con.unregister("_df")
        con.execute(f"COMMENT ON TABLE {name} IS '{TABLE_COMMENTS[name]}'")
    con.execute("ALTER TABLE invoices ALTER paid_date TYPE DATE")
    con.close()
    tmp.replace(path)
    return path


if __name__ == "__main__":
    from datadesk.config import get_settings

    p = build_database(get_settings().duckdb_path)
    con = duckdb.connect(str(p), read_only=True)
    for t in TABLE_COMMENTS:
        print(f"{t:14s} {con.execute(f'SELECT count(*) FROM {t}').fetchone()[0]:>7,} rows")
