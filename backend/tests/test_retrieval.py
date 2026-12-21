from datadesk.answer import NO_DOC_ANSWER, extractive_answer


def test_restricted_collections_never_leave_qdrant(app_state, policy):
    idx = app_state.index
    allowed = policy.collections_for("employee", idx.collections())
    for q in ["Project Saffron acquisition", "merit increase budget", "discount authority", "board minutes"]:
        for p in idx.search(q, allowed, k=10):
            assert p.collection in allowed


def test_executive_finds_board_minutes(app_state, policy):
    allowed = policy.collections_for("executive", app_state.index.collections())
    top = app_state.index.search("What is Project Saffron?", allowed, k=3)
    assert top[0].doc_id == "board-minutes-oct-2025"


def test_extractive_answer_cites_and_quotes(app_state, policy):
    allowed = policy.collections_for("employee", app_state.index.collections())
    q = "How many days of earned leave do I get?"
    text, cited = extractive_answer(q, app_state.index.search(q, allowed), idf=app_state.index.bm25.idf)
    assert "18 days" in text and cited[0] == 0


def test_off_topic_question_gets_no_answer(app_state, policy):
    allowed = policy.collections_for("employee", app_state.index.collections())
    q = "What is the capital of Australia?"
    text, cited = extractive_answer(q, app_state.index.search(q, allowed), idf=app_state.index.bm25.idf)
    assert text == NO_DOC_ANSWER and cited == []
