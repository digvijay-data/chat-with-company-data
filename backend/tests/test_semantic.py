from datetime import date

import pytest

from datadesk.semantic import build_sql, parse_time


@pytest.mark.parametrize(
    "q,expected",
    [
        ("revenue in fy26", [(date(2025, 4, 1), date(2026, 3, 31))]),
        ("revenue in q1 fy26", [(date(2025, 4, 1), date(2025, 6, 30))]),
        ("revenue in q3 2025", [(date(2025, 7, 1), date(2025, 9, 30))]),
        ("orders in october 2025", [(date(2025, 10, 1), date(2025, 10, 31))]),
        ("revenue last quarter", [(date(2025, 10, 1), date(2025, 12, 31))]),
        ("revenue in h1 2025", [(date(2025, 1, 1), date(2025, 6, 30))]),
    ],
)
def test_time_parsing(q, expected):
    assert parse_time(q)[0] == expected


def test_compare_years_groups_by_year():
    plan = build_sql("Compare revenue in 2024 and 2025 by channel")
    assert "year(o.order_date) AS year" in plan.sql and "o.channel AS channel" in plan.sql


def test_filter_value_is_not_a_dimension():
    plan = build_sql("Revenue from Pune customers in 2025")
    assert "c.city = 'Pune'" in plan.sql and "customer_name" not in plan.sql


def test_top_n():
    plan = build_sql("Top 3 products in Personal Care by units sold")
    assert plan.sql.strip().endswith("LIMIT 3") and "p.category = 'Personal Care'" in plan.sql


def test_unknown_question_returns_none():
    assert build_sql("What is the weather in Mumbai?") is None
