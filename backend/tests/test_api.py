from conftest import login


def test_login_and_me(client):
    body = login(client, "arjun")
    assert body["user"]["role"] == "sales_rep" and body["token"]
    assert client.get("/api/me").json()["region"] == "West"


def test_wrong_password_and_lockout(client):
    client.cookies.clear()
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "priya", "password": "nope"}).status_code == 401
    r = client.post("/api/auth/login", json={"username": "priya", "password": "demo1234"})
    assert r.status_code == 429


def test_chat_requires_login(client):
    client.cookies.clear()
    assert client.post("/api/chat", json={"question": "Revenue in 2025"}).status_code == 401


def test_bearer_token_works(client):
    token = login(client, "neha")["token"]
    client.cookies.clear()
    r = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200 and r.json()["username"] == "neha"


def test_tampered_token_is_rejected(client):
    token = login(client, "meera")["token"]
    client.cookies.clear()
    head, payload, sig = token.split(".")
    r = client.get("/api/me", headers={"Authorization": f"Bearer {head}.{payload}.{sig[::-1]}"})
    assert r.status_code == 401


def test_admin_endpoints_are_admin_only(client):
    login(client, "vikram")
    assert client.get("/api/admin/audit").status_code == 403
    login(client, "asha")
    assert client.get("/api/admin/audit").status_code == 200
    assert {r["role"] for r in client.get("/api/admin/policy").json()["roles"]} >= {"admin", "sales_rep"}


def test_access_view_hides_columns(client):
    login(client, "arjun")
    tables = {t["table"]: t for t in client.get("/api/me/access").json()["tables"]}
    assert "employees" not in tables
    assert "cogs" not in tables["orders"]["columns"] and tables["orders"]["row_filter"] == "region = 'West'"


def test_chat_data_docs_and_denial_are_audited(client):
    login(client, "arjun")
    r = client.post("/api/chat", json={"question": "Revenue by region in 2025"}).json()
    assert r["route"] == "data" and r["outcome"] == "answered"
    assert [row[0] for row in r["sql"]["rows"]] == ["West"]
    r = client.post("/api/chat", json={"question": "Who approves a 12% discount?"}).json()
    assert r["route"] == "docs" and "Regional Sales Manager" in r["answer"]
    r = client.post("/api/chat", json={"question": "Average salary by department"}).json()
    assert r["outcome"] == "denied" and r["denied_resource"] == "table:employees" and not r["sql"]["rows"]
    login(client, "asha")
    events = client.get("/api/admin/audit?outcome=denied").json()["events"]
    assert any(e["username"] == "arjun" and e["denied_resource"] == "table:employees" for e in events)
