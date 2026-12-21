import pytest

from datadesk.config import get_settings
from datadesk.sql_guard import AccessDenied, GuardError, guard_sql, run_query


def _guard(sql, user, policy, columns):
    return guard_sql(sql, user, policy.for_role(user.role), columns)


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE orders",
        "DELETE FROM orders",
        "UPDATE products SET unit_price = 0",
        "SELECT 1; DROP TABLE orders",
        "COPY orders TO '/tmp/x.csv'",
        "ATTACH '/tmp/x.db' AS x",
        "PRAGMA database_list",
        "INSTALL httpfs",
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM '/etc/passwd'",
        "SELECT * FROM glob('/*')",
        "SELECT * FROM information_schema.tables",
        "SELECT getenv('HOME')",
        "SELECT * INTO t FROM orders",
        "",
    ],
)
def test_unsafe_sql_is_refused(sql, users, policy, columns):
    with pytest.raises(GuardError):
        _guard(sql, users["asha"], policy, columns)


@pytest.mark.parametrize(
    "sql,resource",
    [
        ("SELECT * FROM employees", "table:employees"),
        ("SELECT annual_salary FROM employees", "table:employees"),
        ("SELECT unit_cost FROM products", "column:products.unit_cost"),
        ("SELECT p.unit_cost FROM products p", "column:products.unit_cost"),
        ("SELECT SUM(cogs) FROM orders", "column:orders.cogs"),
        ("WITH t AS (SELECT * FROM invoices) SELECT * FROM t", "table:invoices"),
    ],
)
def test_sales_rep_is_denied(sql, resource, users, policy, columns):
    with pytest.raises(AccessDenied) as e:
        _guard(sql, users["arjun"], policy, columns)
    assert e.value.resource == resource


def test_row_filter_is_applied_to_every_reference(users, policy, columns):
    g = _guard(
        "SELECT o.region, COUNT(*) FROM orders o JOIN customers c USING (customer_id) GROUP BY o.region",
        users["arjun"],
        policy,
        columns,
    )
    res = run_query(get_settings().duckdb_path, g)
    assert [r[0] for r in res.rows] == ["West"]
    assert any("row filter on orders" in n for n in g.notes)


def test_select_star_cannot_reveal_hidden_columns(users, policy, columns):
    g = _guard("SELECT * FROM products", users["meera"], policy, columns)
    res = run_query(get_settings().duckdb_path, g)
    assert "unit_cost" not in res.columns
    assert "unit_price" in res.columns


def test_cte_named_like_a_table_cannot_bypass_policy(users, policy, columns):
    # a CTE called "employees" built from orders is fine; it never touches the real employees table
    g = _guard(
        "WITH employees AS (SELECT region FROM orders) SELECT DISTINCT region FROM employees",
        users["arjun"],
        policy,
        columns,
    )
    res = run_query(get_settings().duckdb_path, g)
    assert res.rows == [["West"]]


def test_row_limit_is_enforced(users, policy, columns):
    g = guard_sql("SELECT * FROM orders", users["asha"], policy.for_role("admin"), columns, row_limit=50)
    res = run_query(get_settings().duckdb_path, g, row_limit=50)
    assert len(res.rows) == 50 and res.truncated


def test_hr_sees_only_hr_expenses(users, policy, columns):
    g = _guard("SELECT DISTINCT department FROM expenses", users["farhan"], policy, columns)
    assert run_query(get_settings().duckdb_path, g).rows == [["HR"]]
