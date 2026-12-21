"""FastAPI service: login, chat, the user's access view, and admin audit endpoints."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from datadesk.assistant import Assistant
from datadesk.config import get_settings
from datadesk.data.seed import build_database
from datadesk.rbac import User, get_policy
from datadesk.retriever import DocumentIndex
from datadesk.sql_guard import table_columns
from datadesk.store import Store

COOKIE = "datadesk_token"


class State:
    assistant: Assistant
    store: Store
    index: DocumentIndex


state = State()


def init_state() -> None:
    s = get_settings()
    if not s.duckdb_path.exists():
        build_database(s.duckdb_path)
    policy = get_policy()
    state.store = Store(s.app_db_path)
    state.store.seed_users(policy)
    state.index = DocumentIndex(s.docs_dir, s.qdrant_target, s.qdrant_collection, s.data_dir)
    state.assistant = Assistant(state.index, state.store, policy)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_state()
    yield


app = FastAPI(title="Nimbus DataDesk API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ------------------------------------------------------------------ auth
class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


_failures: dict[str, deque] = defaultdict(deque)
MAX_FAILURES, WINDOW_S = 5, 300


def _issue(user: User) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": user.username, "role": user.role, "iat": now, "exp": now + timedelta(minutes=s.jwt_ttl_minutes)},
        s.jwt_secret,
        algorithm="HS256",
    )


def current_user(request: Request) -> User:
    token = request.cookies.get(COOKIE)
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:]
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    try:
        claims = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired or invalid") from e
    # the role is read from the user store on every request, so a role change applies immediately
    user = state.store.get_user(claims["sub"])
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account disabled")
    return user


def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrators only")
    return user


@app.post("/api/auth/login")
def login(body: LoginBody, response: Response):
    key = body.username.lower()
    q = _failures[key]
    now = time.time()
    while q and now - q[0] > WINDOW_S:
        q.popleft()
    if len(q) >= MAX_FAILURES:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed attempts. Try again in a few minutes.")
    user = state.store.verify(key, body.password)
    if user is None:
        q.append(now)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong username or password")
    q.clear()
    token = _issue(user)
    s = get_settings()
    response.set_cookie(
        COOKIE, token, httponly=True, samesite="lax", secure=s.cookie_secure, max_age=s.jwt_ttl_minutes * 60, path="/"
    )
    return {"token": token, "user": _user_view(user)}


@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


def _user_view(user: User) -> dict:
    role = get_policy().for_role(user.role)
    return {
        "username": user.username,
        "name": user.name,
        "role": user.role,
        "role_label": role.label,
        "region": user.region,
    }


@app.get("/api/me")
def me(user: User = Depends(current_user)):
    return _user_view(user)


@app.get("/api/me/access")
def my_access(user: User = Depends(current_user)):
    """What this user can see: document collections and titles, tables and columns, row filters."""
    s = get_settings()
    role = get_policy().for_role(user.role)
    cols = table_columns(str(s.duckdb_path))
    allowed = get_policy().collections_for(user.role, state.index.collections())
    docs = [
        {"doc_id": d.doc_id, "title": d.title, "collection": d.collection, "updated": d.updated}
        for d in state.index.documents
        if d.collection in allowed
    ]
    tables = []
    for t in role.allowed_tables():
        tables.append(
            {
                "table": t,
                "columns": [c for c in cols.get(t, []) if c not in role.hidden(t)],
                "hidden_columns": sorted(role.hidden(t)),
                "row_filter": role.row_filter(t, user),
            }
        )
    return {
        "user": _user_view(user),
        "collections": allowed,
        "documents": docs,
        "tables": tables,
        "mode": "live" if s.live() else "demo",
    }


# ------------------------------------------------------------------ chat
class Turn(BaseModel):
    question: str = Field(max_length=2000)
    sql: str | None = Field(default=None, max_length=8000)


class ChatBody(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    history: list[Turn] = Field(default_factory=list, max_length=10)


@app.post("/api/chat")
def chat(body: ChatBody, user: User = Depends(current_user)):
    result = state.assistant.ask(user, body.question.strip(), [t.model_dump() for t in body.history])
    return result.to_dict()


# ------------------------------------------------------------------ admin
@app.get("/api/admin/audit")
def audit(limit: int = 200, outcome: str | None = None, _: User = Depends(admin_user)):
    return {"events": state.store.audit(min(limit, 1000), outcome), "stats": state.store.audit_stats()}


@app.get("/api/admin/users")
def users(_: User = Depends(admin_user)):
    return {"users": state.store.list_users()}


@app.get("/api/admin/policy")
def policy_matrix(_: User = Depends(admin_user)):
    policy = get_policy()
    collections = state.index.collections()
    return {
        "collections": collections,
        "tables": list(table_columns(str(get_settings().duckdb_path))),
        "roles": [
            {
                "role": r.name,
                "label": r.label,
                "collections": policy.collections_for(r.name, collections),
                "tables": r.allowed_tables(),
                "hidden_columns": {k: list(v) for k, v in r.hidden_columns.items()},
                "row_filters": r.row_filters,
            }
            for r in policy.roles.values()
        ],
    }


@app.post("/api/admin/reindex")
def reindex(_: User = Depends(admin_user)):
    return {"chunks": state.index.reindex()}


@app.get("/api/health")
def health():
    s = get_settings()
    return {
        "ok": True,
        "mode": "live" if s.live() else "demo",
        "vector_store": "qdrant",
        "qdrant": "server" if state.index.remote else "embedded",
        "chunks": len(state.index.chunks),
    }
