"""Role-based access control: one policy file governs documents and database access."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from datadesk.config import get_settings

ALL_TABLES = ["products", "customers", "orders", "invoices", "expenses", "employees", "sales_targets"]


@dataclass(frozen=True)
class User:
    username: str
    name: str
    role: str
    region: str = "All"
    employee_id: int | None = None


@dataclass(frozen=True)
class RolePolicy:
    name: str
    label: str
    docs: tuple[str, ...]
    tables: tuple[str, ...]
    hidden_columns: dict[str, tuple[str, ...]] = field(default_factory=dict)
    row_filters: dict[str, str] = field(default_factory=dict)

    def can_read_collection(self, collection: str) -> bool:
        return "*" in self.docs or collection in self.docs

    def allowed_tables(self) -> list[str]:
        return list(ALL_TABLES) if "*" in self.tables else [t for t in ALL_TABLES if t in self.tables]

    def can_query(self, table: str) -> bool:
        return table in self.allowed_tables()

    def hidden(self, table: str) -> set[str]:
        return set(self.hidden_columns.get(table, ()))

    def row_filter(self, table: str, user: User) -> str | None:
        template = self.row_filters.get(table)
        if not template:
            return None
        # values come from the signed-in user's profile, quoted defensively
        region = user.region.replace("'", "''")
        return template.format(region=region, employee_id=int(user.employee_id or -1))


@dataclass(frozen=True)
class Policy:
    roles: dict[str, RolePolicy]
    users: list[dict]

    def for_role(self, role: str) -> RolePolicy:
        if role not in self.roles:
            raise KeyError(f"unknown role {role!r}")
        return self.roles[role]

    def collections_for(self, role: str, all_collections: list[str]) -> list[str]:
        rp = self.for_role(role)
        return [c for c in all_collections if rp.can_read_collection(c)]


def load_policy(path: Path | None = None) -> Policy:
    raw = yaml.safe_load((path or get_settings().policy_file).read_text())
    roles = {}
    for name, spec in raw["roles"].items():
        roles[name] = RolePolicy(
            name=name,
            label=spec.get("label", name),
            docs=tuple(spec.get("docs", [])),
            tables=tuple(spec.get("tables", [])),
            hidden_columns={t: tuple(c) for t, c in (spec.get("hidden_columns") or {}).items()},
            row_filters=dict(spec.get("row_filters") or {}),
        )
    return Policy(roles=roles, users=list(raw.get("users", [])))


@lru_cache
def get_policy() -> Policy:
    return load_policy()
