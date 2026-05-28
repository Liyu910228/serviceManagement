from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    admin_username: str
    admin_password: str
    app_secret_key: str
    database_path: Path
    frontend_origins: list[str]
    session_ttl_hours: int
    login_max_failures: int
    login_lock_minutes: int


def get_settings() -> Settings:
    database_path = Path(os.getenv("DATABASE_PATH", "./data/service_management.db"))
    if not database_path.is_absolute():
        database_path = ROOT_DIR / database_path

    origins = [
        item.strip()
        for item in os.getenv("FRONTEND_ORIGINS", "http://127.0.0.1:3000,http://localhost:3000").split(",")
        if item.strip()
    ]

    return Settings(
        admin_username=os.getenv("ADMIN_USERNAME", "admin"),
        admin_password=os.getenv("ADMIN_PASSWORD", "ChangeMe123!"),
        app_secret_key=os.getenv("APP_SECRET_KEY", "dev-only-change-me"),
        database_path=database_path,
        frontend_origins=origins,
        session_ttl_hours=int(os.getenv("SESSION_TTL_HOURS", "12")),
        login_max_failures=int(os.getenv("LOGIN_MAX_FAILURES", "5")),
        login_lock_minutes=int(os.getenv("LOGIN_LOCK_MINUTES", "10")),
    )

