from __future__ import annotations

import os
import base64
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


@dataclass(frozen=True)
class Settings:
    google_client_id: str
    google_client_secret: str
    google_redirect_uri: str
    google_calendar_id: str
    mongodb_uri: str
    mongodb_database: str
    frontend_origins: tuple[str, ...]
    session_secret: str
    token_encryption_key: str
    session_ttl_hours: int
    working_hours_start: int
    working_hours_end: int
    slot_step_minutes: int
    default_timezone: str


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    session_secret = os.getenv("SESSION_SECRET", os.getenv("JWT_SECRET", "")).strip()
    token_encryption_key = os.getenv("TOKEN_ENCRYPTION_KEY", "").strip()
    if not token_encryption_key and session_secret:
        derived_key = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=b"shared-calendar-backend-v1",
            info=b"google-oauth-token-encryption",
        ).derive(session_secret.encode("utf-8"))
        token_encryption_key = base64.urlsafe_b64encode(derived_key).decode("ascii")

    origins = tuple(
        origin.strip()
        for origin in os.getenv(
            "FRONTEND_ORIGINS",
            os.getenv("FRONTEND_URL", "http://localhost:3000"),
        ).split(",")
        if origin.strip()
    )
    session_ttl_hours = int(os.getenv("SESSION_TTL_HOURS", "168"))
    working_hours_start = int(os.getenv("WORKING_HOURS_START", "9"))
    working_hours_end = int(os.getenv("WORKING_HOURS_END", "18"))
    slot_step_minutes = int(os.getenv("SLOT_STEP_MINUTES", "30"))
    default_timezone = os.getenv("DEFAULT_TIMEZONE", "Asia/Kolkata").strip()

    if not origins or "*" in origins:
        raise ValueError("FRONTEND_ORIGINS must contain exact origins and cannot use '*'.")
    if not 0 <= working_hours_start < working_hours_end <= 23:
        raise ValueError("Working hours must satisfy 0 <= start < end <= 23.")
    if slot_step_minutes <= 0:
        raise ValueError("SLOT_STEP_MINUTES must be a positive integer.")
    if session_ttl_hours <= 0:
        raise ValueError("SESSION_TTL_HOURS must be a positive integer.")
    try:
        ZoneInfo(default_timezone)
    except ZoneInfoNotFoundError as error:
        raise ValueError("DEFAULT_TIMEZONE must be a valid IANA timezone.") from error

    return Settings(
        google_client_id=os.getenv("GOOGLE_CLIENT_ID", "").strip(),
        google_client_secret=os.getenv("GOOGLE_CLIENT_SECRET", "").strip(),
        google_redirect_uri=os.getenv(
            "GOOGLE_REDIRECT_URI", "http://localhost:8000/auth/callback"
        ).strip(),
        google_calendar_id=os.getenv(
            "GOOGLE_CALENDAR_ID",
            os.getenv("SHARED_CALENDAR_ID", ""),
        ).strip(),
        mongodb_uri=os.getenv("MONGODB_URI", "").strip(),
        mongodb_database=os.getenv("MONGODB_DATABASE", "shared_calendar").strip(),
        frontend_origins=origins,
        session_secret=session_secret,
        token_encryption_key=token_encryption_key,
        session_ttl_hours=session_ttl_hours,
        working_hours_start=working_hours_start,
        working_hours_end=working_hours_end,
        slot_step_minutes=slot_step_minutes,
        default_timezone=default_timezone,
    )
