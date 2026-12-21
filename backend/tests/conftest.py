import os
import tempfile

import pytest

# isolated, offline environment for every test run
os.environ["DATADESK_MODE"] = "demo"
os.environ["DATADESK_QDRANT_LOCATION"] = os.environ.get("TEST_QDRANT_URL", ":memory:")
os.environ["DATADESK_DATA_DIR"] = tempfile.mkdtemp(prefix="datadesk-test-")
os.environ.pop("ANTHROPIC_API_KEY", None)


@pytest.fixture(scope="session")
def app_state():
    from datadesk.api import init_state, state

    init_state()
    return state


@pytest.fixture(scope="session")
def policy():
    from datadesk.rbac import get_policy

    return get_policy()


@pytest.fixture(scope="session")
def users(policy):
    from datadesk.rbac import User

    return {u["username"]: User(u["username"], u["name"], u["role"], u.get("region", "All")) for u in policy.users}


@pytest.fixture(scope="session")
def columns(app_state):
    from datadesk.config import get_settings
    from datadesk.sql_guard import table_columns

    return table_columns(str(get_settings().duckdb_path))


@pytest.fixture()
def client(app_state):
    from fastapi.testclient import TestClient

    from datadesk.api import app

    with TestClient(app) as c:
        yield c


def login(client, username, password="demo1234"):
    client.cookies.clear()
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()
