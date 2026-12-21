"""Runtime settings, read from environment variables (or a .env file)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PACKAGE_DIR = Path(__file__).resolve().parent
BACKEND_DIR = PACKAGE_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="DATADESK_", extra="ignore")

    # "demo" runs fully offline (rule-based router, text-to-SQL and extractive answers).
    # "live" uses Claude for routing, SQL writing and answer writing. "auto" picks live when a key exists.
    mode: str = "auto"
    model: str = "claude-opus-5-5"
    effort: str = "medium"

    data_dir: Path = BACKEND_DIR / "var"
    docs_dir: Path = PACKAGE_DIR / "docs"
    policy_file: Path = PACKAGE_DIR / "policy.yaml"

    # Qdrant: ":memory:" (tests), a local folder path (default), or a server URL such as http://qdrant:6333
    qdrant_location: str = ""
    qdrant_collection: str = "company_docs"

    jwt_secret: str = "change-me-in-production-please-32b+"
    jwt_ttl_minutes: int = 480
    cookie_secure: bool = False

    sql_row_limit: int = 500
    sql_timeout_s: float = 5.0
    top_k: int = 5

    @property
    def duckdb_path(self) -> Path:
        return self.data_dir / "company.duckdb"

    @property
    def app_db_path(self) -> Path:
        return self.data_dir / "app.sqlite"

    @property
    def qdrant_target(self) -> str:
        return self.qdrant_location or str(self.data_dir / "qdrant")

    def live(self) -> bool:
        if self.mode == "demo":
            return False
        if self.mode == "live":
            return True
        import os

        return bool(os.environ.get("ANTHROPIC_API_KEY"))


@lru_cache
def get_settings() -> Settings:
    return Settings()
