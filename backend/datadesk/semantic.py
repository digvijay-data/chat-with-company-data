"""Offline text-to-SQL: a small semantic layer that turns common business questions into SQL.

Used in demo mode (no API key) and as the fallback when the LLM is unavailable. It knows the
company's metrics (revenue, margin, receivables, expenses, headcount...), dimensions (region,
category, channel, customer, month...) and filters (time ranges, named values, top-N).

The SQL it writes is plain SQL over the base tables. It is NOT trusted: it goes through the
same SQL guard and policy rewrite as LLM-written SQL.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

DATA_AS_OF = date(2025, 12, 31)  # last day in the demo database

ALIAS = {"orders": "o", "invoices": "i", "expenses": "x", "employees": "e", "customers": "c", "products": "p"}
DATE_COL = {
    "orders": "o.order_date",
    "invoices": "i.invoice_date",
    "expenses": "x.expense_date",
    "employees": "e.hire_date",
    "customers": "c.onboarded_on",
}


@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    expr: str
    base: str
    fmt: str  # inr | pct | int | num
    phrases: tuple[str, ...]
    where: str = ""


METRICS = [
    Metric(
        "aov",
        "average order value",
        "SUM(o.net_revenue) / NULLIF(COUNT(DISTINCT o.order_id), 0)",
        "orders",
        "inr",
        ("average order value", "avg order value", "aov", "average order size"),
    ),
    Metric(
        "gross_margin_pct",
        "gross margin %",
        "100.0 * (SUM(o.net_revenue) - SUM(o.cogs)) / NULLIF(SUM(o.net_revenue), 0)",
        "orders",
        "pct",
        ("gross margin", "margin %", "margin percent", "margins", "margin"),
    ),
    Metric("gross_profit", "gross profit", "SUM(o.net_revenue - o.cogs)", "orders", "inr", ("gross profit", "profit")),
    Metric(
        "avg_discount_pct",
        "average discount %",
        "100.0 * AVG(o.discount_pct)",
        "orders",
        "pct",
        ("average discount", "avg discount", "discount rate", "discount level"),
    ),
    Metric(
        "return_rate_pct",
        "return rate %",
        "100.0 * AVG(CASE WHEN o.status = 'Returned' THEN 1 ELSE 0 END)",
        "orders",
        "pct",
        ("return rate", "returns rate", "share of returns"),
    ),
    Metric(
        "units", "units sold", "SUM(o.quantity)", "orders", "int", ("units sold", "units", "quantity sold", "volume")
    ),
    Metric(
        "orders",
        "orders",
        "COUNT(DISTINCT o.order_id)",
        "orders",
        "int",
        ("number of orders", "how many orders", "order count", "orders count", "orders placed", "total orders"),
    ),
    Metric(
        "revenue",
        "net revenue",
        "SUM(o.net_revenue)",
        "orders",
        "inr",
        ("net revenue", "revenue", "sales", "turnover", "billing", "sold"),
    ),
    Metric(
        "overdue", "overdue receivables", "SUM(i.total_amount)", "invoices", "inr", ("overdue",), "i.status = 'Overdue'"
    ),
    Metric(
        "receivables",
        "outstanding receivables",
        "SUM(i.total_amount)",
        "invoices",
        "inr",
        ("outstanding", "receivable", "unpaid", "pending payment", "dues", "owe", "collections due"),
        "i.status IN ('Open', 'Overdue')",
    ),
    Metric(
        "gst",
        "GST charged",
        "SUM(i.gst_amount)",
        "invoices",
        "inr",
        ("gst collected", "gst charged", "gst amount", "gst"),
    ),
    Metric(
        "invoiced",
        "invoiced amount",
        "SUM(i.total_amount)",
        "invoices",
        "inr",
        ("invoiced", "invoice value", "invoice amount"),
    ),
    Metric(
        "expenses",
        "operating expenses",
        "SUM(x.amount)",
        "expenses",
        "inr",
        ("expenses", "expense", "spend", "spent", "opex", "costs"),
    ),
    Metric(
        "payroll",
        "annual payroll",
        "SUM(e.annual_salary)",
        "employees",
        "inr",
        ("payroll", "salary bill", "total salary", "salary cost"),
        "e.status = 'Active'",
    ),
    Metric(
        "avg_salary",
        "average salary",
        "AVG(e.annual_salary)",
        "employees",
        "inr",
        ("average salary", "avg salary", "average pay", "average ctc", "salary", "salaries", "ctc"),
        "e.status = 'Active'",
    ),
    Metric(
        "headcount",
        "headcount",
        "COUNT(*)",
        "employees",
        "int",
        ("headcount", "how many employees", "number of employees", "employee count", "staff count", "how many people"),
        "e.status = 'Active'",
    ),
    Metric(
        "customers",
        "customers",
        "COUNT(DISTINCT c.customer_id)",
        "customers",
        "int",
        ("how many customers", "number of customers", "customer count", "count of customers"),
    ),
    Metric(
        "products",
        "products",
        "COUNT(*)",
        "products",
        "int",
        ("how many products", "number of products", "how many skus", "number of skus", "sku count"),
    ),
]

# dimension -> base table -> (sql expression, joins needed)
DIMENSIONS: dict[str, dict[str, tuple[str, tuple[str, ...]]]] = {
    "region": {
        "orders": ("o.region", ()),
        "invoices": ("c.region", ("c",)),
        "customers": ("c.region", ()),
        "employees": ("e.region", ()),
    },
    "category": {
        "orders": ("p.category", ("p",)),
        "invoices": ("p.category", ("o", "p")),
        "products": ("p.category", ()),
        "expenses": ("x.category", ()),
    },
    "product": {
        "orders": ("p.product_name", ("p",)),
        "invoices": ("p.product_name", ("o", "p")),
        "products": ("p.product_name", ()),
    },
    "channel": {"orders": ("o.channel", ()), "invoices": ("o.channel", ("o",))},
    "customer": {
        "orders": ("c.customer_name", ("c",)),
        "invoices": ("c.customer_name", ("c",)),
        "customers": ("c.customer_name", ()),
    },
    "segment": {"orders": ("c.segment", ("c",)), "invoices": ("c.segment", ("c",)), "customers": ("c.segment", ())},
    "city": {"orders": ("c.city", ("c",)), "invoices": ("c.city", ("c",)), "customers": ("c.city", ())},
    "state": {"orders": ("c.state", ("c",)), "invoices": ("c.state", ("c",)), "customers": ("c.state", ())},
    "department": {"expenses": ("x.department", ()), "employees": ("e.department", ())},
    "vendor": {"expenses": ("x.vendor", ())},
    "title": {"employees": ("e.title", ())},
    "status": {"orders": ("o.status", ()), "invoices": ("i.status", ()), "employees": ("e.status", ())},
}
DIM_WORDS = {
    "region": ["regions", "region", "zone", "zones"],
    "category": ["categories", "category"],
    "product": ["products", "product", "skus", "sku", "items"],
    "channel": ["channels", "channel"],
    "customer": ["customers", "customer", "accounts", "account", "clients", "client", "buyers"],
    "segment": ["segments", "segment"],
    "city": ["cities", "city"],
    "state": ["states", "state"],
    "department": ["departments", "department", "dept", "teams", "team", "function"],
    "vendor": ["vendors", "vendor", "suppliers", "supplier"],
    "title": ["titles", "title", "designations", "designation", "job title"],
    "status": ["status", "statuses"],
}
TIME_DIMS = {
    "month": [
        "monthly",
        "by month",
        "per month",
        "each month",
        "month wise",
        "month-wise",
        "month on month",
        "trend",
        "over time",
        "mom",
    ],
    "quarter": ["quarterly", "by quarter", "per quarter", "each quarter", "quarter wise", "quarter-wise", "qoq"],
    "year": ["yearly", "by year", "per year", "each year", "annual", "year wise", "year on year", "yoy", "growth"],
}
VALUES = {
    "region": ["North", "South", "East", "West"],
    "category": ["Beverages", "Snacks", "Personal Care", "Home Care", "Staples"],
    "expense_category": [
        "Travel",
        "Trade Promotion",
        "Client Entertainment",
        "Fuel",
        "Warehouse Rent",
        "Freight",
        "Packaging",
        "Audit Fees",
        "Bank Charges",
        "Software",
        "Recruitment",
        "Training",
        "Employee Welfare",
        "Digital Ads",
        "Influencer",
        "Events",
        "Print",
        "Cloud",
        "Hardware",
    ],
    "channel": ["General Trade", "Modern Trade", "E-commerce"],
    "segment": ["Kirana Distributor", "Retail Chain", "Online Marketplace", "HoReCa"],
    "department": ["Sales", "Operations", "Finance", "HR", "Marketing", "Technology"],
    "city": [
        "Delhi",
        "Lucknow",
        "Jaipur",
        "Chandigarh",
        "Bengaluru",
        "Chennai",
        "Hyderabad",
        "Kochi",
        "Kolkata",
        "Bhubaneswar",
        "Patna",
        "Guwahati",
        "Mumbai",
        "Pune",
        "Ahmedabad",
        "Indore",
    ],
}
VALUE_ALIASES = {
    "ecommerce": "E-commerce",
    "e commerce": "E-commerce",
    "online": "E-commerce",
    "gt": "General Trade",
    "mt": "Modern Trade",
    "kirana": "Kirana Distributor",
    "distributors": "Kirana Distributor",
    "retail chains": "Retail Chain",
    "marketplaces": "Online Marketplace",
    "horeca": "HoReCa",
    "bangalore": "Bengaluru",
    "bombay": "Mumbai",
    "tech": "Technology",
    "it team": "Technology",
    "ops": "Operations",
    "human resources": "HR",
    "ads": "Digital Ads",
    "rent": "Warehouse Rent",
}
VALUE_WORDS = "|".join(
    sorted({v.lower() for vals in VALUES.values() for v in vals} | set(VALUE_ALIASES), key=len, reverse=True)
)
MONTHS = {
    m: i
    for i, m in enumerate(
        [
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ],
        1,
    )
}
MONTHS.update({k[:3]: v for k, v in list(MONTHS.items())})
MONTHS["sept"] = 9


@dataclass
class SqlPlan:
    sql: str
    explanation: str
    formats: dict[str, str] = field(default_factory=dict)
    chart: dict | None = None
    metric_label: str = ""


def _has(q: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", q) is not None


def _quarter_range(year: int, q: int) -> tuple[date, date]:
    start = date(year, 3 * (q - 1) + 1, 1)
    end = date(year + (q == 4), (3 * q) % 12 + 1, 1) - timedelta(days=1)
    return start, end


def _month_range(year: int, m: int) -> tuple[date, date]:
    end = date(year + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    return date(year, m, 1), end


def parse_time(q: str) -> tuple[list[tuple[date, date]], str, bool]:
    """Return (ranges, label, compare_years). Several ranges are OR-ed (used for year comparisons)."""
    m = re.search(r"\bq([1-4])\s*fy\s*'?(\d{2,4})\b", q)
    if m:  # Indian fiscal quarter: FY26 Q1 = Apr-Jun 2025
        fy = int(m.group(2)) % 100 + 2000
        fq = int(m.group(1))
        cal_q, year = (fq + 1, fy - 1) if fq <= 3 else (1, fy)
        return [_quarter_range(year, cal_q)], f"Q{fq} FY{fy % 100}", False
    m = re.search(r"\bh([12])\s*fy\s*'?(\d{2,4})\b", q)
    if m:
        fy = int(m.group(2)) % 100 + 2000
        start = date(fy - 1, 4, 1) if m.group(1) == "1" else date(fy - 1, 10, 1)
        end = date(fy - 1, 9, 30) if m.group(1) == "1" else date(fy, 3, 31)
        return [(start, end)], f"H{m.group(1)} FY{fy % 100}", False
    m = re.search(r"\bfy\s*'?(\d{2,4})\b", q)
    if m:
        fy = int(m.group(1)) % 100 + 2000
        return [(date(fy - 1, 4, 1), date(fy, 3, 31))], f"FY{fy % 100} (Apr {fy - 1} to Mar {fy})", False
    m = re.search(r"\bq([1-4])\s*(?:of\s*)?(20\d{2})\b", q) or re.search(r"\b(20\d{2})\s*q([1-4])\b", q)
    if m:
        a, b = m.groups()
        q_, y = (int(a), int(b)) if len(a) == 1 else (int(b), int(a))
        return [_quarter_range(y, q_)], f"Q{q_} {y}", False
    m = re.search(r"\bh([12])\s*(20\d{2})\b", q)
    if m:
        y = int(m.group(2))
        return (
            [(date(y, 1, 1), date(y, 6, 30)) if m.group(1) == "1" else (date(y, 7, 1), date(y, 12, 31))],
            f"H{m.group(1)} {y}",
            False,
        )
    m = re.search(r"\b(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\w*\s*,?\s*(20\d{2})\b", q)
    if m:
        mo, y = MONTHS[m.group(1)], int(m.group(2))
        return [_month_range(y, mo)], f"{date(y, mo, 1):%B %Y}", False
    if _has(q, "last quarter") or _has(q, "previous quarter"):
        return [_quarter_range(2025, 4)], "Q4 2025 (the last full quarter)", False
    if _has(q, "last month"):
        return [_month_range(2025, 12)], "December 2025", False
    m = re.search(r"\blast\s+(\d{1,2})\s+months\b", q)
    if m:
        n = int(m.group(1))
        start = date(2025 - (n > 12), (12 - n) % 12 + 1, 1) if n <= 12 else date(2024, 1, 1)
        return [(start, DATA_AS_OF)], f"the last {n} months", False
    years = sorted({int(y) for y in re.findall(r"\b(202[45])\b", q)})
    if len(years) >= 2:
        return [(date(y, 1, 1), date(y, 12, 31)) for y in years], " vs ".join(map(str, years)), True
    if years:
        return [(date(years[0], 1, 1), date(years[0], 12, 31))], str(years[0]), False
    if _has(q, "this year") or _has(q, "ytd") or _has(q, "year to date"):
        return [(date(2025, 1, 1), DATA_AS_OF)], "2025", False
    if _has(q, "last year"):
        return [(date(2024, 1, 1), date(2024, 12, 31))], "2024", False
    return [], "", False


def _find_values(q: str, kind: str) -> list[str]:
    found = [v for v in VALUES[kind] if _has(q, v.lower())]
    for alias, v in VALUE_ALIASES.items():
        if v in VALUES[kind] and _has(q, alias) and v not in found:
            found.append(v)
    return found


def _pick_metrics(q: str) -> list[Metric]:
    hits: list[tuple[int, Metric]] = []
    taken: list[tuple[int, int]] = []
    for m in METRICS:
        for ph in m.phrases:
            for mt in re.finditer(rf"(?<![a-z0-9]){re.escape(ph)}(?![a-z0-9])", q):
                span = mt.span()
                if any(s < span[1] and span[0] < e for s, e in taken):
                    continue
                taken.append(span)
                if all(h[1].key != m.key for h in hits):
                    hits.append((span[0], m))
    hits.sort(key=lambda h: h[0])
    metrics = [h[1] for h in hits]
    if not metrics:
        return []
    base = metrics[0].base
    return [m for m in metrics if m.base == base]


def _pick_dims(q: str, base: str, metric_keys: set[str]) -> list[str]:
    dims = []
    for dim, words in DIM_WORDS.items():
        if base not in DIMENSIONS[dim]:
            continue
        for w in words:
            if _has(q, w):
                if dim == "customer" and "customers" in metric_keys:
                    continue
                if re.search(rf"\b({VALUE_WORDS})\s+{w}\b", q):
                    continue  # "Pune customers" filters by Pune; it does not ask for a per-customer split
                if dim == "product" and "products" in metric_keys:
                    continue
                if dim == "status" and base != "invoices" and not re.search(r"\b(by|per|each|which)\s+status", q):
                    continue
                dims.append(dim)
                break
    return dims


def build_sql(question: str) -> SqlPlan | None:
    q = " " + question.lower().replace("’", "'").replace("-wise", " wise") + " "
    q = re.sub(r"[?!.,;:]", " ", q)
    q = re.sub(r"\s+", " ", q)

    if re.search(r"\b(target|attainment|achievement|achieved|achieve|quota)\b", q):
        return _target_plan(q)
    if re.search(r"\b(price|prices|mrp|cost of|unit cost|how much (does|is))\b", q) and not _pick_metrics(q):
        return _price_plan(q)

    metrics = _pick_metrics(q)
    if not metrics:
        return None
    base = metrics[0].base
    a = ALIAS[base]
    joins: list[str] = []
    where: list[str] = [m.where for m in metrics[:1] if m.where]

    def need(alias: str):
        if alias in joins or alias == a:
            return
        if alias == "p" and base == "invoices":
            need("o")
        joins.append(alias)

    metric_keys = {m.key for m in metrics}
    dims = _pick_dims(q, base, metric_keys)

    # filters on named values
    filter_labels = []
    for kind, dim in [
        ("region", "region"),
        ("channel", "channel"),
        ("segment", "segment"),
        ("city", "city"),
        ("department", "department"),
    ]:
        vals = _find_values(q, kind)
        if vals and dim in DIMENSIONS and base in DIMENSIONS[dim]:
            expr, req = DIMENSIONS[dim][base]
            for r in req:
                need(r)
            where.append(
                f"{expr} IN ({', '.join(repr(v) for v in vals)})" if len(vals) > 1 else f"{expr} = '{vals[0]}'"
            )
            filter_labels.append(" / ".join(vals))
            if dim in dims and len(vals) == 1:
                dims.remove(dim)
    cat_kind = "expense_category" if base == "expenses" else "category"
    cats = _find_values(q, cat_kind)
    if cats and base in DIMENSIONS["category"]:
        expr, req = DIMENSIONS["category"][base]
        for r in req:
            need(r)
        where.append(f"{expr} IN ({', '.join(repr(v) for v in cats)})" if len(cats) > 1 else f"{expr} = '{cats[0]}'")
        filter_labels.append(" / ".join(cats))
        if "category" in dims and len(cats) == 1:
            dims.remove("category")
    if base == "invoices" and "overdue" not in metric_keys and _has(q, "paid") and "unpaid" not in q:
        where = ["i.status = 'Paid'"]

    ranges, time_label, compare_years = parse_time(q)
    time_dim = None
    for td, words in TIME_DIMS.items():
        if any(_has(q, w) for w in words):
            time_dim = td
            break
    scoped = re.search(r"\bby (month|quarter) (?:in|for|during) (20\d{2})\b", q)
    if scoped:  # "... show revenue by month in 2025" sets the window for the series
        y = int(scoped.group(2))
        ranges, time_label = [(date(y, 1, 1), date(y, 12, 31))], str(y)
    if compare_years and time_dim is None:
        time_dim = "year"
    if time_dim == "year" and not ranges and base in DATE_COL:
        pass
    if ranges and base in DATE_COL:
        col = DATE_COL[base]
        parts = [f"{col} BETWEEN DATE '{s}' AND DATE '{e}'" for s, e in ranges]
        where.append(parts[0] if len(parts) == 1 else "(" + " OR ".join(parts) + ")")

    select: list[str] = []
    group: list[str] = []
    formats: dict[str, str] = {}
    if time_dim and base in DATE_COL:
        col = DATE_COL[base]
        expr = {
            "month": f"strftime({col}, '%Y-%m')",
            "quarter": f"CAST(year({col}) AS VARCHAR) || '-Q' || CAST(quarter({col}) AS VARCHAR)",
            "year": f"year({col})",
        }[time_dim]
        select.append(f"{expr} AS {time_dim}")
        group.append(expr)
    for d in dims[:2]:
        expr, req = DIMENSIONS[d][base]
        for r in req:
            need(r)
        select.append(f"{expr} AS {d}")
        group.append(expr)
    for m in metrics:
        if m.base != base:
            continue
        if m.where and m.where not in where:
            where.append(m.where)
        select.append(f"ROUND({m.expr}, 2) AS {m.key}")
        formats[m.key] = m.fmt

    join_sql = {
        ("orders", "p"): "JOIN products p ON p.product_id = o.product_id",
        ("orders", "c"): "JOIN customers c ON c.customer_id = o.customer_id",
        ("invoices", "c"): "JOIN customers c ON c.customer_id = i.customer_id",
        ("invoices", "o"): "JOIN orders o ON o.order_id = i.order_id",
        ("invoices", "p"): "JOIN products p ON p.product_id = o.product_id",
    }
    sql = f"SELECT {', '.join(select)}\nFROM {base} {a}"
    for j in joins:
        sql += "\n" + join_sql[(base, j)]
    if where:
        sql += "\nWHERE " + "\n  AND ".join(dict.fromkeys(where))
    if group:
        sql += "\nGROUP BY " + ", ".join(group)

    top = re.search(r"\b(top|bottom|best|worst|highest|lowest|largest|biggest|smallest|least|most)\s*(\d+)?\b", q)
    asc = bool(top and top.group(1) in ("bottom", "worst", "lowest", "smallest", "least"))
    first_metric = next(m.key for m in metrics if m.base == base)
    if time_dim:
        sql += f"\nORDER BY {time_dim}" + (f", {first_metric} DESC" if dims else "")
    elif dims:
        sql += f"\nORDER BY {first_metric} {'ASC' if asc else 'DESC'}"
        n = int(top.group(2)) if top and top.group(2) else (5 if top and top.group(1) in ("top", "bottom") else None)
        if n is None and dims[0] in ("customer", "product", "city", "vendor"):
            n = 10
        if n:
            sql += f"\nLIMIT {n}"

    label = metrics[0].label
    parts = [label]
    if dims:
        parts.append("by " + " and ".join(dims[:2]))
    if time_dim:
        parts.append(f"by {time_dim}")
    if filter_labels:
        parts.append("for " + ", ".join(filter_labels))
    if time_label:
        parts.append(f"in {time_label}")
    chart = None
    if time_dim and not dims:
        chart = {"type": "line", "x": time_dim, "y": first_metric}
    elif time_dim and dims:
        chart = {"type": "line", "x": time_dim, "y": first_metric, "series": dims[0]}
    elif dims:
        chart = {"type": "bar", "x": dims[0], "y": first_metric}
    text = " ".join(parts)
    return SqlPlan(sql=sql, explanation=text[0].upper() + text[1:], formats=formats, chart=chart, metric_label=label)


def _target_plan(q: str) -> SqlPlan:
    ranges, label, _ = parse_time(q)
    where = []
    regions = _find_values(q, "region")
    if regions:
        where.append(f"t.region IN ({', '.join(repr(r) for r in regions)})")
    quarters = []
    for s, e in ranges:
        d = s
        while d <= e:
            quarters.append(f"{d.year}-Q{(d.month - 1) // 3 + 1}")
            d = date(d.year + (d.month >= 10), (d.month + 2) % 12 + 1, 1)
    if quarters:
        where.append(f"t.quarter IN ({', '.join(repr(x) for x in dict.fromkeys(quarters))})")
    sql = (
        "WITH actual AS (\n"
        "  SELECT region,\n"
        "         CAST(year(order_date) AS VARCHAR) || '-Q' || CAST(quarter(order_date) AS VARCHAR) AS quarter,\n"
        "         SUM(net_revenue) AS revenue\n"
        "  FROM orders GROUP BY 1, 2\n)\n"
        "SELECT t.region, t.quarter, t.target_revenue, ROUND(a.revenue, 2) AS revenue,\n"
        "       ROUND(100.0 * a.revenue / t.target_revenue, 1) AS attainment_pct\n"
        "FROM sales_targets t\nLEFT JOIN actual a ON a.region = t.region AND a.quarter = t.quarter"
    )
    if where:
        sql += "\nWHERE " + " AND ".join(where)
    sql += "\nORDER BY t.quarter, t.region"
    explanation = "Revenue vs target by region and quarter" + (f" in {label}" if label else "")
    return SqlPlan(
        sql=sql,
        explanation=explanation,
        formats={"target_revenue": "inr", "revenue": "inr", "attainment_pct": "pct"},
        chart={
            "type": "bar",
            "x": "region" if len(set(quarters)) == 1 else "quarter",
            "y": "attainment_pct",
            **({} if len(set(quarters)) == 1 else {"series": "region"}),
        },
        metric_label="target attainment %",
    )


def _price_plan(q: str) -> SqlPlan:
    cats = _find_values(q, "category")
    words = [
        w
        for w in re.findall(r"[a-z]{3,}", q)
        if w
        not in {
            "price",
            "prices",
            "what",
            "the",
            "list",
            "much",
            "does",
            "cost",
            "how",
            "for",
            "our",
            "are",
            "all",
            "mrp",
            "unit",
            "landed",
            "products",
            "product",
            "show",
            "give",
            "with",
        }
    ]
    where = []
    if cats:
        where.append(f"category IN ({', '.join(repr(c) for c in cats)})")
    elif words:
        where.append("(" + " OR ".join(f"lower(product_name) LIKE '%{w}%'" for w in words[:4]) + ")")
    cost = re.search(r"\b(unit cost|cost price|landed cost|our cost)\b", q)
    sql = "SELECT sku, product_name, category, unit_price" + (", unit_cost" if cost else "") + " FROM products"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY category, product_name"
    return SqlPlan(
        sql=sql,
        explanation="List prices from the product catalogue",
        formats={"unit_price": "inr"},
        metric_label="list price",
    )
