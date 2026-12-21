"""Live-mode code paths with a scripted fake model (no API key or network needed)."""

import datadesk.answer as answer_mod
import datadesk.router as router_mod
import datadesk.text2sql as t2s
from datadesk.assistant import Assistant


class FakeLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    def json(self, system, user, schema, max_tokens=8000):
        self.prompts.append((system, user))
        return self.replies.pop(0)


def sql_reply(sql, explanation="test", answerable=True):
    return {
        "answerable": answerable,
        "sql": sql,
        "explanation": explanation,
        "chart_type": "none",
        "chart_x": "",
        "chart_y": "",
    }


def test_llm_sql_is_still_guarded(monkeypatch, users, policy):
    fake = FakeLLM([sql_reply("SELECT full_name, annual_salary FROM employees")])
    monkeypatch.setattr(t2s, "get_llm", lambda: fake)
    ans = t2s.answer_with_sql("list salaries", users["arjun"], policy.for_role("sales_rep"))
    assert ans.denied is not None and ans.result is None
    assert ans.engine == "claude" and ans.attempts == 1  # no retries around an access denial


def test_prompt_schema_only_shows_permitted_columns(monkeypatch, users, policy):
    fake = FakeLLM([sql_reply("SELECT COUNT(*) AS n FROM orders")])
    monkeypatch.setattr(t2s, "get_llm", lambda: fake)
    ans = t2s.answer_with_sql("how many orders", users["arjun"], policy.for_role("sales_rep"))
    system = fake.prompts[0][0]
    assert "employees" not in system and "cogs" not in system and "unit_cost" not in system
    assert "region = 'West'" in system
    assert ans.result is not None and ans.result.rows[0][0] > 0


def test_guard_errors_are_fed_back_for_repair(monkeypatch, users, policy):
    fake = FakeLLM(
        [sql_reply("SELECT revenue FROM orders"), sql_reply("SELECT SUM(net_revenue) AS revenue FROM orders")]
    )
    monkeypatch.setattr(t2s, "get_llm", lambda: fake)
    ans = t2s.answer_with_sql("total revenue", users["asha"], policy.for_role("admin"))
    assert ans.attempts == 2 and ans.result is not None
    assert "failed" in fake.prompts[1][1]


def test_live_answer_uses_cited_passages(monkeypatch, app_state, users):
    monkeypatch.setattr(router_mod, "get_llm", lambda: FakeLLM([{"route": "docs", "reason": "policy"}]))
    monkeypatch.setattr(
        answer_mod,
        "get_llm",
        lambda: FakeLLM(
            [{"answerable": True, "answer": "You get **18 days** of earned leave [1].", "cited_passages": [1, 9]}]
        ),
    )
    monkeypatch.setattr("datadesk.config.Settings.live", lambda self: True)
    a = Assistant(app_state.index, app_state.store, app_state.assistant.policy)
    res = a.ask(users["meera"], "How many days of earned leave do I get?")
    assert res.engine == "claude" and res.outcome == "answered"
    assert [c.n for c in res.citations] == [1]  # out-of-range citation numbers are dropped
