"""The assistant: route -> retrieve and/or query (under the user's policy) -> answer -> audit."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field

from datadesk.answer import (
    NO_DOC_ANSWER,
    doc_coverage,
    extractive_answer,
    guess_format,
    jsonable,
    llm_answer,
    summarize_rows,
)
from datadesk.config import get_settings
from datadesk.rbac import Policy, User
from datadesk.retriever import DocumentIndex, Passage
from datadesk.router import route_question
from datadesk.store import Store
from datadesk.text2sql import SqlAnswer, answer_with_sql


@dataclass
class Citation:
    n: int
    doc_id: str
    title: str
    section: str
    collection: str
    snippet: str


@dataclass
class ChatResult:
    answer: str
    route: str
    route_reason: str
    outcome: str  # answered | denied | no_answer | error
    engine: str
    citations: list[Citation] = field(default_factory=list)
    sql: dict | None = None
    policy_notes: list[str] = field(default_factory=list)
    denied_resource: str = ""
    trace: list[str] = field(default_factory=list)
    latency_ms: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


class Assistant:
    def __init__(self, index: DocumentIndex, store: Store, policy: Policy):
        self.index = index
        self.store = store
        self.policy = policy

    def ask(self, user: User, question: str, history: list[dict] | None = None) -> ChatResult:
        started = time.perf_counter()
        role = self.policy.for_role(user.role)
        live = get_settings().live()
        allowed = self.policy.collections_for(user.role, self.index.collections())

        def probe(q: str) -> float:
            return doc_coverage(q, self.index.search(q, allowed, k=3), self.index.bm25.idf)

        r = route_question(question, history, doc_probe=probe)
        trace = [f"Router: {r.route} ({r.reason})"]

        passages: list[Passage] = []
        sql_ans: SqlAnswer | None = None
        if r.route in ("docs", "both"):
            passages = self.index.search(question, allowed, k=get_settings().top_k)
            trace.append(
                f"Retriever: searched {len(allowed)} collection(s) you can read "
                f"({', '.join(allowed)}); {len(passages)} passage(s)"
            )
        if r.route in ("data", "both"):
            sql_ans = answer_with_sql(question, user, role, history)
            trace.append(
                f"Text-to-SQL ({sql_ans.engine}): {sql_ans.plan.explanation or 'no query'}"
                + (f", {sql_ans.attempts} attempt(s)" if sql_ans.attempts > 1 else "")
            )
            if sql_ans.denied is not None:
                trace.append(f"Policy: denied ({sql_ans.denied.resource}); nothing was executed")
            for note in sql_ans.notes:
                trace.append(f"Policy: {note}")
            if sql_ans.result is not None:
                trace.append(f"DuckDB: {len(sql_ans.result.rows)} row(s) in {sql_ans.result.elapsed_ms} ms")

        result = self._compose(question, r.route, r.reason, passages, sql_ans, live)
        result.trace = trace + result.trace
        result.latency_ms = round((time.perf_counter() - started) * 1000, 1)
        self.store.log(
            user,
            question,
            r.route,
            result.outcome,
            sql=(sql_ans.executed_sql or sql_ans.plan.sql) if sql_ans else "",
            tables=sql_ans.tables if sql_ans else [],
            doc_ids=sorted({c.doc_id for c in result.citations}),
            denied=result.denied_resource,
            engine=result.engine,
            latency_ms=result.latency_ms,
        )
        return result

    # ------------------------------------------------------------------ compose
    def _compose(
        self, question: str, route: str, reason: str, passages: list[Passage], sql_ans: SqlAnswer | None, live: bool
    ) -> ChatResult:
        engine = "claude" if live else "rules"
        res = ChatResult(answer="", route=route, route_reason=reason, outcome="answered", engine=engine)

        # ---- database part
        data_text = ""
        cols = rows = None
        if sql_ans is not None:
            res.policy_notes = sql_ans.notes
            if sql_ans.denied is not None:
                res.denied_resource = sql_ans.denied.resource
                data_text = f"🔒 {sql_ans.denied} I can't show it, and I haven't tried to work around the restriction."
            elif sql_ans.error:
                data_text = sql_ans.error
            elif sql_ans.result is not None:
                cols, rows = sql_ans.result.columns, sql_ans.result.rows
                data_text = summarize_rows(cols, rows, sql_ans.plan.explanation, sql_ans.plan.formats)
            if sql_ans.plan.sql:
                formats = {c: sql_ans.plan.formats.get(c) or guess_format(c) for c in (cols or [])}
                res.sql = {
                    "query": sql_ans.plan.sql.strip(),
                    "executed": sql_ans.executed_sql,
                    "explanation": sql_ans.plan.explanation,
                    "engine": sql_ans.engine,
                    "columns": cols or [],
                    "rows": [[jsonable(v) for v in r] for r in (rows or [])],
                    "truncated": bool(sql_ans.result and sql_ans.result.truncated),
                    "formats": formats,
                    "chart": sql_ans.plan.chart if rows and len(rows) > 1 else None,
                }

        # ---- documents part
        doc_text, cited = "", []
        if route in ("docs", "both"):
            doc_text, cited = extractive_answer(question, passages, idf=self.index.bm25.idf)

        # ---- live mode: let Claude write the final answer from the same material
        if live and not res.denied_resource:
            use_passages = passages if route in ("docs", "both") else None
            out = llm_answer(question, use_passages, cols, rows, sql_ans.plan.explanation if sql_ans else "")
            if out is not None:
                text, cited_llm, answerable = out
                res.answer = text
                res.citations = self._citations(passages, cited_llm)
                if not answerable:
                    res.outcome = "no_answer"
                return res
            res.engine = "rules"

        # ---- offline composition
        pieces = [p for p in (data_text, doc_text if doc_text != NO_DOC_ANSWER or route == "docs" else "") if p]
        res.answer = "\n\n".join(pieces) or NO_DOC_ANSWER
        res.citations = self._citations(passages, cited)
        if res.denied_resource:
            res.outcome = "denied"
        elif sql_ans is not None and (sql_ans.error and sql_ans.result is None) and not cited:
            res.outcome = "no_answer" if route == "both" or not sql_ans.plan.sql else "error"
        elif route == "docs" and not cited:
            res.outcome = "no_answer"
        return res

    @staticmethod
    def _citations(passages: list[Passage], cited: list[int]) -> list[Citation]:
        out = []
        for i in cited:
            if 0 <= i < len(passages):
                p = passages[i]
                out.append(Citation(i + 1, p.doc_id, p.title, p.section, p.collection, p.text[:600]))
        return out
