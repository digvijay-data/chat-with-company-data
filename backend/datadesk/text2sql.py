"""Text-to-SQL with Claude, constrained to the user's view of the database.

The model only ever sees the schema the user's role is allowed to see (hidden columns and
forbidden tables are left out of the prompt). Whatever SQL it writes still goes through the SQL
guard, so the prompt is a convenience, not the security boundary. Guard or database errors are fed
back for up to two repairs. Access-denied errors are final: the model is told not to work around them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

from datadesk.config import get_settings
from datadesk.llm import LLMError, get_llm
from datadesk.rbac import RolePolicy, User, get_policy
from datadesk.semantic import DATA_AS_OF, SqlPlan, build_sql
from datadesk.sql_guard import (
    AccessDenied,
    GuardError,
    QueryResult,
    connect_ro,
    guard_sql,
    run_query,
    table_columns,
)

SQL_SCHEMA = {
    "type": "object",
    "properties": {
        "answerable": {"type": "boolean"},
        "sql": {"type": "string"},
        "explanation": {"type": "string"},
        "chart_type": {"type": "string", "enum": ["none", "bar", "line"]},
        "chart_x": {"type": "string"},
        "chart_y": {"type": "string"},
    },
    "required": ["answerable", "sql", "explanation", "chart_type", "chart_x", "chart_y"],
    "additionalProperties": False,
}

SYSTEM_TEMPLATE = """You write DuckDB SQL for Nimbus Retail Pvt Ltd, an Indian FMCG distributor.
The data runs from 2024-01-01 to {as_of}. "This year" is 2025; "last quarter" is Q4 2025.
The Indian financial year runs April to March: FY26 = 2025-04-01 to 2026-03-31; Q1 FY26 = Apr-Jun 2025.
Money is in Indian rupees. net_revenue excludes GST.

You can use ONLY these tables and columns (this is everything the user is allowed to see):
{schema}

Rules:
- One SELECT statement (CTEs are fine). No DDL/DML, no PRAGMA, no file or table functions.
- Use only the columns listed. If the question needs data that is not listed, set answerable=false and
  explain what is missing. Never guess a column name and never try to reach data that is not listed.
- Round money and percentages to 2 decimals. Give columns short snake_case aliases.
- Sort meaningfully; add LIMIT for "top N" questions and keep results under 200 rows.
- explanation: one short sentence on what the query computes, for a business user.
- chart: "line" for a time series, "bar" for a comparison across categories, "none" for a single value
  or a long table. chart_x / chart_y are output column names ("" when chart_type is "none")."""


@dataclass
class SqlAnswer:
    plan: SqlPlan
    executed_sql: str = ""
    result: QueryResult | None = None
    notes: list[str] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)
    attempts: int = 0
    engine: str = "rules"
    denied: AccessDenied | None = None
    error: str = ""


@lru_cache(maxsize=64)
def schema_for(role_name: str, region: str, db_path: str) -> str:
    role = get_policy().for_role(role_name)
    cols = table_columns(db_path)
    con = connect_ro(db_path)
    lines = []
    try:
        types = {
            (t, c): dt
            for t, c, dt in con.execute(
                "SELECT table_name, column_name, data_type FROM information_schema.columns WHERE table_schema='main'"
            ).fetchall()
        }
        comments = dict(con.execute("SELECT table_name, comment FROM duckdb_tables()").fetchall())
        for t in role.allowed_tables():
            visible = [c for c in cols.get(t, []) if c not in role.hidden(t)]
            col_desc = []
            for c in visible:
                desc = f"{c} {types[(t, c)]}"
                if types[(t, c)] == "VARCHAR" and c not in (
                    "customer_name",
                    "product_name",
                    "full_name",
                    "email",
                    "phone",
                    "pan",
                    "invoice_id",
                    "sku",
                ):
                    vals = [r[0] for r in con.execute(f"SELECT DISTINCT {c} FROM {t} ORDER BY 1 LIMIT 21").fetchall()]
                    if len(vals) <= 20:
                        desc += " (" + ", ".join(map(str, vals)) + ")"
                col_desc.append(desc)
            line = f"- {t}: {comments.get(t) or ''}\n    " + "; ".join(col_desc)
            filt = role.row_filters.get(t)
            if filt:
                line += f"\n    (rows are limited to: {filt.format(region=region, employee_id='you')})"
            lines.append(line)
    finally:
        con.close()
    return "\n".join(lines)


def _execute(plan_sql: str, user: User, role: RolePolicy) -> tuple[str, QueryResult, list[str], list[str]]:
    s = get_settings()
    guarded = guard_sql(plan_sql, user, role, table_columns(str(s.duckdb_path)), s.sql_row_limit)
    result = run_query(s.duckdb_path, guarded, s.sql_row_limit, s.sql_timeout_s)
    return guarded.sql, result, guarded.notes, guarded.tables


def answer_with_sql(question: str, user: User, role: RolePolicy, history: list[dict] | None = None) -> SqlAnswer:
    llm = get_llm()
    if llm is not None:
        out = _llm_sql(llm, question, user, role, history)
        if out is not None:
            return out
    plan = build_sql(question)
    if plan is None:
        return SqlAnswer(plan=SqlPlan(sql="", explanation=""), error="I could not turn this question into a query.")
    ans = SqlAnswer(plan=plan, attempts=1)
    try:
        ans.executed_sql, ans.result, ans.notes, ans.tables = _execute(plan.sql, user, role)
    except AccessDenied as e:
        ans.denied = e
    except GuardError as e:
        ans.error = str(e)
    return ans


def _llm_sql(llm, question: str, user: User, role: RolePolicy, history) -> SqlAnswer | None:
    s = get_settings()
    system = SYSTEM_TEMPLATE.format(as_of=DATA_AS_OF, schema=schema_for(role.name, user.region, str(s.duckdb_path)))
    convo = ""
    if history:
        convo = (
            "Earlier in this conversation:\n"
            + "\n".join(f"Q: {h.get('question', '')}\nSQL: {h.get('sql', '') or '(none)'}" for h in history[-3:])
            + "\n\n"
        )
    prompt = f"{convo}Question: {question}"
    ans: SqlAnswer | None = None
    for attempt in range(1, 4):
        try:
            out = llm.json(system, prompt, SQL_SCHEMA)
        except LLMError:
            return ans  # fall back to the rule engine (or keep the last error)
        chart = None
        if out["chart_type"] != "none" and out["chart_x"] and out["chart_y"]:
            chart = {"type": out["chart_type"], "x": out["chart_x"], "y": out["chart_y"]}
        plan = SqlPlan(sql=out["sql"], explanation=out["explanation"], chart=chart)
        ans = SqlAnswer(plan=plan, attempts=attempt, engine="claude")
        if not out["answerable"] or not out["sql"].strip():
            ans.error = out["explanation"] or "The data you can access does not answer this question."
            return ans
        try:
            ans.executed_sql, ans.result, ans.notes, ans.tables = _execute(out["sql"], user, role)
            return ans
        except AccessDenied as e:
            ans.denied = e
            return ans
        except GuardError as e:
            ans.error = str(e)
            prompt = (
                f"{convo}Question: {question}\n\nYour previous SQL:\n{out['sql']}\n\nIt failed: {e}\n"
                "Fix the SQL. Use only the listed tables and columns."
            )
    return ans
