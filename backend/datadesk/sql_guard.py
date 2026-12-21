"""SQL guard: validate any SQL (rule-written or LLM-written) and rewrite it under the user's policy.

Defence in depth, in this order:
1. Parse with sqlglot. Exactly one read-only statement (SELECT / UNION / WITH ... SELECT).
2. Block DDL/DML, PRAGMA/SET/ATTACH/COPY, file and network table functions, system catalogs.
3. Every table must be a known company table the role may query (CTE names are allowed).
4. Columns hidden from the role are refused by name, with a clear message.
5. Every table reference is replaced by a policy view: a subquery that projects only the
   visible columns and applies the role's row filter. So even `SELECT *` or a join the checks
   did not foresee can only see what the policy allows.
6. A row limit is enforced, and the query runs on a read-only DuckDB connection with external
   access disabled and a timeout.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import duckdb
import sqlglot
from sqlglot import exp

from datadesk.rbac import ALL_TABLES, RolePolicy, User

BLOCKED_FUNCTIONS = {
    "read_csv",
    "read_csv_auto",
    "read_parquet",
    "read_json",
    "read_json_auto",
    "read_ndjson",
    "read_text",
    "read_blob",
    "parquet_scan",
    "csv_scan",
    "glob",
    "query",
    "query_table",
    "getenv",
    "current_setting",
    "duckdb_settings",
    "duckdb_tables",
    "duckdb_columns",
    "duckdb_databases",
    "duckdb_extensions",
    "sqlite_scan",
    "postgres_scan",
    "iceberg_scan",
    "delta_scan",
    "read_xlsx",
    "httpfs",
    "load",
    "install",
}
BLOCKED_NODES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Create,
    exp.Alter,
    exp.Command,
    exp.Pragma,
    exp.Set,
    exp.Copy,
    exp.Merge,
    exp.TruncateTable,
    exp.Use,
    exp.Transaction,
    exp.Commit,
    exp.Rollback,
    exp.Attach,
    exp.Detach,
    exp.Install,
    exp.Into,
)


class GuardError(Exception):
    """The SQL is unsafe or malformed."""


class AccessDenied(Exception):
    """The SQL is valid but asks for data the user's role cannot see."""

    def __init__(self, message: str, resource: str):
        super().__init__(message)
        self.resource = resource


@dataclass
class GuardedQuery:
    original: str
    sql: str
    tables: list[str]
    notes: list[str] = field(default_factory=list)


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list]
    truncated: bool
    elapsed_ms: float


def connect_ro(db_path: str | Path) -> duckdb.DuckDBPyConnection:
    """Read-only connection with file/network access disabled. Every reader uses the same settings
    (DuckDB refuses two connections to one file with different configurations)."""
    return duckdb.connect(str(db_path), read_only=True, config={"enable_external_access": False})


@lru_cache(maxsize=4)
def table_columns(db_path: str) -> dict[str, list[str]]:
    con = connect_ro(db_path)
    try:
        out: dict[str, list[str]] = {}
        for t, c in con.execute(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = 'main' ORDER BY table_name, ordinal_position"
        ).fetchall():
            out.setdefault(t, []).append(c)
        return out
    finally:
        con.close()


def _function_name(node: exp.Func) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.name).lower()
    return node.sql_name().lower()


def guard_sql(
    sql: str, user: User, role: RolePolicy, columns: dict[str, list[str]], row_limit: int = 500
) -> GuardedQuery:
    text = sql.strip().rstrip(";").strip()
    if not text:
        raise GuardError("Empty query.")
    try:
        statements = [s for s in sqlglot.parse(text, read="duckdb") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise GuardError(f"Could not parse SQL: {str(e).splitlines()[0]}") from e
    if len(statements) != 1:
        raise GuardError("Only one SQL statement is allowed.")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise GuardError("Only read-only SELECT queries are allowed.")

    for node in tree.walk():
        if isinstance(node, BLOCKED_NODES):
            raise GuardError(f"Statement type {type(node).__name__.upper()} is not allowed.")
        if isinstance(node, exp.Func):
            name = _function_name(node)
            if name in BLOCKED_FUNCTIONS or name.startswith(("read_", "duckdb_", "pg_")):
                raise GuardError(f"Function {name}() is not allowed.")

    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    base_tables: list[exp.Table] = []
    alias_to_table: dict[str, str] = {}
    for t in tree.find_all(exp.Table):
        if isinstance(t.this, exp.Func) or not isinstance(t.this, exp.Identifier):
            raise GuardError("Table functions and file paths are not allowed in FROM.")
        name = t.name.lower()
        if t.args.get("catalog") or (t.db and t.db.lower() != "main"):
            raise GuardError(f"Schema-qualified table {t.sql()} is not allowed.")
        if not t.db and name in cte_names:
            continue
        if name not in ALL_TABLES:
            raise GuardError(f"Unknown table {name!r}. Available tables: {', '.join(ALL_TABLES)}.")
        if not role.can_query(name):
            raise AccessDenied(
                f"Your role ({role.label}) does not have access to the {name} table.", resource=f"table:{name}"
            )
        base_tables.append(t)
        alias_to_table[(t.alias or name).lower()] = name

    referenced = sorted({t.name.lower() for t in base_tables})
    hidden_any = {tbl: role.hidden(tbl) for tbl in referenced if role.hidden(tbl)}
    if hidden_any:
        for col in tree.find_all(exp.Column):
            cname = col.name.lower()
            qual = col.table.lower() if col.table else ""
            if qual:
                tbl = alias_to_table.get(qual)
                if tbl and cname in hidden_any.get(tbl, set()):
                    raise AccessDenied(
                        f"Your role ({role.label}) cannot see {tbl}.{cname}.", resource=f"column:{tbl}.{cname}"
                    )
            else:
                for tbl, hidden in hidden_any.items():
                    if cname in hidden and cname in columns.get(tbl, []):
                        raise AccessDenied(
                            f"Your role ({role.label}) cannot see {tbl}.{cname}.", resource=f"column:{tbl}.{cname}"
                        )

    notes: list[str] = []
    for t in base_tables:
        name = t.name.lower()
        visible = [c for c in columns.get(name, []) if c not in role.hidden(name)]
        where = role.row_filter(name, user)
        view_sql = f"SELECT {', '.join(visible)} FROM main.{name}" + (f" WHERE {where}" if where else "")
        view = exp.Subquery(
            this=sqlglot.parse_one(view_sql, read="duckdb"),
            alias=exp.TableAlias(this=exp.to_identifier(t.alias or name)),
        )
        t.replace(view)
        if where and f"row filter on {name}: {where}" not in notes:
            notes.append(f"row filter on {name}: {where}")
        hidden = sorted(role.hidden(name))
        if hidden and f"hidden in {name}: {', '.join(hidden)}" not in notes:
            notes.append(f"hidden in {name}: {', '.join(hidden)}")

    # enforce a row limit (one extra row tells us the result was truncated)
    if isinstance(tree, exp.Select):
        lim = tree.args.get("limit")
        current = None
        if lim is not None:
            try:
                current = int(lim.expression.name if lim.expression is not None else lim.this.name)
            except (AttributeError, ValueError):
                current = None
        if current is None or current > row_limit:
            tree = tree.limit(row_limit + 1)
        final = tree.sql(dialect="duckdb")
    else:
        final = f"SELECT * FROM ({tree.sql(dialect='duckdb')}) AS _q LIMIT {row_limit + 1}"

    return GuardedQuery(original=text, sql=final, tables=referenced, notes=notes)


def run_query(db_path: Path, guarded: GuardedQuery, row_limit: int = 500, timeout_s: float = 5.0) -> QueryResult:
    con = connect_ro(db_path)
    timer = threading.Timer(timeout_s, con.interrupt)
    started = time.perf_counter()
    timer.start()
    try:
        cur = con.execute(guarded.sql)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
    except duckdb.InterruptException as e:
        raise GuardError(f"Query took longer than {timeout_s:.0f}s and was stopped.") from e
    except duckdb.Error as e:
        raise GuardError(f"Database error: {str(e).splitlines()[0]}") from e
    finally:
        timer.cancel()
        con.close()
    truncated = len(rows) > row_limit
    rows = rows[:row_limit]
    return QueryResult(
        columns=cols,
        rows=[list(r) for r in rows],
        truncated=truncated,
        elapsed_ms=round((time.perf_counter() - started) * 1000, 1),
    )
