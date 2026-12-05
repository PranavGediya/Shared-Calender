from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from jose import JWTError, jwt

from app.config import get_settings

JWT_ALGORITHM = "HS256"
OAUTH_STATE_TTL_SECONDS = 600


def _secret() -> bytes:
    value = get_settings().session_secret
    if len(value) < 32:
        raise HTTPException(
            status_code=503,
            detail="SESSION_SECRET must contain at least 32 characters.",
        )
    return value.encode("utf-8")


def _fernet() -> Fernet:
    key = get_settings().token_encryption_key
    if not key:
        raise HTTPException(
            status_code=503,
            detail="Set SESSION_SECRET or TOKEN_ENCRYPTION_KEY to encrypt Google credentials.",
        )
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as error:
        raise HTTPException(
            status_code=503,
            detail="TOKEN_ENCRYPTION_KEY must be a valid Fernet key.",
        ) from error


def create_oauth_state() -> str:
    payload = f"{int(time.time())}.{secrets.token_urlsafe(24)}"
    signature = hmac.new(_secret(), payload.encode("ascii"), hashlib.sha256).hexdigest()
    raw = f"{payload}.{signature}".encode("ascii")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def verify_oauth_state(state: str) -> bool:
    try:
        padded = state + "=" * (-len(state) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii")).decode("ascii")
        issued_at_text, nonce, signature = raw.split(".", 2)
        issued_at = int(issued_at_text)
    except (ValueError, UnicodeDecodeError):
        return False

    payload = f"{issued_at_text}.{nonce}"
    expected = hmac.new(_secret(), payload.encode("ascii"), hashlib.sha256).hexdigest()
    age = int(time.time()) - issued_at
    return (
        hmac.compare_digest(signature, expected)
        and 0 <= age <= OAUTH_STATE_TTL_SECONDS
    )


def create_session_token(email: str, name: str, user_id: str) -> str:
    settings = get_settings()
    expires_at = datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours)
    return jwt.encode(
        {"sub": email, "name": name, "uid": user_id, "exp": expires_at},
        _secret(),
        algorithm=JWT_ALGORITHM,
    )


def decode_session_token(token: str) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, _secret(), algorithms=[JWT_ALGORITHM])
    except JWTError as error:
        raise HTTPException(status_code=401, detail="Invalid or expired session.") from error

    if not isinstance(payload.get("sub"), str) or not payload["sub"]:
        raise HTTPException(status_code=401, detail="Invalid session identity.")
    return payload


def encrypt_credentials(credentials_json: str) -> str:
    return _fernet().encrypt(credentials_json.encode("utf-8")).decode("ascii")


def decrypt_credentials(encrypted_credentials: str) -> dict[str, Any]:
    try:
        raw = _fernet().decrypt(encrypted_credentials.encode("ascii"))
        value = json.loads(raw)
    except (InvalidToken, UnicodeEncodeError, json.JSONDecodeError) as error:
        raise HTTPException(
            status_code=500,
            detail="Stored Google credentials could not be decrypted.",
        ) from error
    if not isinstance(value, dict):
        raise HTTPException(
            status_code=500,
            detail="Stored Google credentials have an invalid format.",
        )
    return value
