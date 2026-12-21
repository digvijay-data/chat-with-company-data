"""Decide where a question should be answered from: documents, the database, or both."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from datadesk.llm import LLMError, get_llm
from datadesk.semantic import build_sql

DOC_CUES = [
    r"\bpolicy\b",
    r"\bpolicies\b",
    r"\bprocess\b",
    r"\bprocedure\b",
    r"\bhow do i\b",
    r"\bhow can i\b",
    r"\bcan i\b",
    r"\bam i\b",
    r"\ballowed\b",
    r"\beligible\b",
    r"\bentitled\b",
    r"\brules?\b",
    r"\bwho (approves|can approve|signs)",
    r"\bapprove\b",
    r"\bguidelines?\b",
    r"\bsop\b",
    r"\bdeadline\b",
    r"\bwhen (is|are|do|should|must)\b",
    r"\bwhat happens\b",
    r"\bminutes\b",
    r"\bstrategy\b",
    r"\bplaybook\b",
    r"\bhandbook\b",
    r"\bleave\b",
    r"\bholidays?\b",
    r"\breimburse",
    r"\ballowance\b",
    r"\bnotice period\b",
    r"\bprobation\b",
    r"\bwhy\b",
    r"\bexplain\b",
    r"\bsteps?\b",
    r"\bbudget(ed)?\b",
    r"\bshelf life\b",
    r"\bincentive\b",
    r"\bterms\b",
    r"\bwhat is project\b",
    r"\bdecided?\b",
    r"\bboard\b",
    r"\bfile[ds]?\b",
    r"\bbonus\b",
    r"\bincrement\b",
    r"\bincrease\b",
    r"\bbands?\b",
    r"\bminimum order\b",
    r"\bpassword\b",
    r"\bphishing\b",
]
DATA_CUES = [
    r"\bhow many\b",
    r"\btotal\b",
    r"\btop \d+\b",
    r"\btop\b",
    r"\btrend\b",
    r"\bby (region|category|channel|month|"
    r"quarter|year|customer|product|segment|department|city|vendor)\b",
    r"\baverage\b",
    r"\bsum\b",
    r"\bcount\b",
    r"\bcompare\b",
    r"\bhighest\b",
    r"\blowest\b",
    r"\bper (month|quarter|region)\b",
    r"\bmonthly\b",
    r"\bquarterly\b",
    r"\bwhich (region|customer|product|category|channel|department)\b",
    r"\b20(24|25)\b",
    r"\blast quarter\b",
    r"\bactual\b",
    r"\bso far\b",
    r"\bshow me\b",
    r"\blist\b",
    r"\bprice of\b",
    r"\bunit cost\b",
    r"\bhow much (revenue|did|have)\b",
    r"\bspend\b",
    r"\bshow\b",
]
DOC_PROBE_THRESHOLD = 0.75
# phrases that almost always mean "look it up in a document", even when a metric word appears
STRONG_DOC_CUES = [
    r"\bhow many days\b",
    r"\bwithin how many\b",
    r"\bwhat happens\b",
    r"\bshould\b",
    r"\bmust\b",
    r"\bbonus\b",
    r"\bincentive\b",
    r"\breach\b",
    r"\bclaims?\b",
    r"\bsubmit\b",
    r"\bwho approves\b",
    r"\bpolicy\b",
    r"\bentitled\b",
    r"\ballowed\b",
    r"^\s*(when|where|who|can|should|how often|how long|am i|is it)\b",
]
BOTH_CUES = [
    r"\bbudget\b",
    r"\bwhy\b",
    r"\bexplain\b",
    r"\bpolicy\b",
    r"\baccording to\b",
    r"\bvs\.? (plan|budget)\b",
    r"\bwithin\b",
    r"\bover\b.*\bbudget\b",
    r"\bbreach",
    r"\bcompliant\b",
]


@dataclass
class Route:
    route: str  # docs | data | both
    reason: str
    data_score: int
    doc_score: int


def _score(q: str, cues: list[str]) -> int:
    return sum(1 for c in cues if re.search(c, q))


def route_rules(question: str, doc_probe: Callable[[str], float] | None = None) -> Route:
    """Rule router. doc_probe(question) returns how well the user's documents cover the question (0-1);
    it settles questions that mention a metric word but carry no explicit aggregation cue."""
    q = question.lower()
    plan = build_sql(question)
    data_score = _score(q, DATA_CUES) + (2 if plan else 0)
    doc_score = _score(q, DOC_CUES) + 2 * _score(q, STRONG_DOC_CUES)
    both = _score(q, BOTH_CUES)
    if plan and doc_score and both and data_score >= 2:
        return Route("both", "needs figures from the database and context from documents", data_score, doc_score)
    if plan and data_score > doc_score:
        cues = _score(q, DATA_CUES)  # 0 = only a metric word, no "total / by X / top / how many ..."
        if cues <= 1 and doc_probe is not None and doc_probe(question) >= (DOC_PROBE_THRESHOLD if cues == 0 else 0.9):
            return Route("docs", "a document answers this directly", data_score, doc_score)
        return Route("data", "asks for a figure the database can compute", data_score, doc_score)
    if doc_score or not plan:
        return Route("docs", "asks about a policy, process or written decision", data_score, doc_score)
    return Route("data", "asks for a figure the database can compute", data_score, doc_score)


ROUTER_SCHEMA = {
    "type": "object",
    "properties": {
        "route": {"type": "string", "enum": ["docs", "data", "both"]},
        "reason": {"type": "string"},
    },
    "required": ["route", "reason"],
    "additionalProperties": False,
}

ROUTER_SYSTEM = """You route questions for Nimbus Retail's internal assistant.
- "data": the answer is a number, list or trend computed from the company database (orders, revenue, invoices,
  receivables, expenses, customers, products, sales targets, employees/headcount).
- "docs": the answer is in written company documents (policies, handbook, playbooks, SOPs, budget memo,
  business reviews, board minutes, strategy notes).
- "both": the answer needs database figures AND document context, e.g. actual spend vs the budget memo,
  or why a metric moved when a review document explains it.
Reply with the route and a one-line reason. Do not answer the question."""


def route_question(
    question: str, history: list[dict] | None = None, doc_probe: Callable[[str], float] | None = None
) -> Route:
    llm = get_llm()
    if llm is None:
        return route_rules(question, doc_probe)
    context = ""
    if history:
        context = "Earlier turns:\n" + "\n".join(f"- {h.get('question', '')}" for h in history[-3:]) + "\n\n"
    try:
        out = llm.json(ROUTER_SYSTEM, f"{context}Question: {question}", ROUTER_SCHEMA, max_tokens=2000)
        return Route(out["route"], out["reason"], -1, -1)
    except LLMError:
        return route_rules(question, doc_probe)
