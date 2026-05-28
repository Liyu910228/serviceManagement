from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from cryptography.fernet import Fernet

from .config import get_settings
from .database import get_db, one


SENSITIVE_PATTERN = re.compile(r"(SECRET|TOKEN|KEY|PASSWORD|PASS|PWD)", re.IGNORECASE)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utc_now().isoformat()


def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 240_000)
    return f"{base64.b64encode(salt).decode()}:{base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    salt_text, digest_text = stored.split(":", 1)
    salt = base64.b64decode(salt_text)
    expected = base64.b64decode(digest_text)
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 240_000)
    return hmac.compare_digest(actual, expected)


def derive_fernet() -> Fernet:
    settings = get_settings()
    digest = hashlib.sha256(settings.app_secret_key.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_text(value: str | None) -> str | None:
    if not value:
        return None
    return derive_fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_text(value: str | None) -> str | None:
    if not value:
        return None
    return derive_fernet().decrypt(value.encode("utf-8")).decode("utf-8")


def redact_text(value: str | None) -> str:
    if not value:
        return ""
    redacted_lines: list[str] = []
    for line in value.splitlines():
        if SENSITIVE_PATTERN.search(line):
            redacted_lines.append(re.sub(r"([A-Za-z0-9_.-]*(SECRET|TOKEN|KEY|PASSWORD|PASS|PWD)[A-Za-z0-9_.-]*\s*[:=]\s*)(.+)", r"\1[REDACTED]", line, flags=re.IGNORECASE))
        else:
            redacted_lines.append(line)
    return "\n".join(redacted_lines)


def redact_json(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: "[REDACTED]" if SENSITIVE_PATTERN.search(str(key)) else redact_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_json(item) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


def create_session(username: str) -> str:
    settings = get_settings()
    token = secrets.token_urlsafe(32)
    expires_at = (utc_now() + timedelta(hours=settings.session_ttl_hours)).isoformat()
    with get_db() as db:
        db.execute(
            "INSERT INTO sessions (token_hash, username, expires_at) VALUES (?, ?, ?)",
            (token_hash(token), username, expires_at),
        )
    return token


def get_session_username(token: str) -> str | None:
    with get_db() as db:
        session = one(db, "SELECT * FROM sessions WHERE token_hash = ?", (token_hash(token),))
        if not session:
            return None
        expires_at = parse_dt(session["expires_at"])
        if not expires_at or expires_at <= utc_now():
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))
            return None
        return session["username"]


def record_audit(actor: str, action: str, target_type: str, target_id: str | None = None, details: dict | None = None) -> None:
    safe_details = json.dumps(redact_json(details or {}), ensure_ascii=False)
    with get_db() as db:
        db.execute(
            "INSERT INTO audit_events (actor, action, target_type, target_id, details) VALUES (?, ?, ?, ?, ?)",
            (actor, action, target_type, target_id, safe_details),
        )

