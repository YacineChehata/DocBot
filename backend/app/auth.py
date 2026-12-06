"""Comptes utilisateurs : hachage des mots de passe (PBKDF2-SHA256) et jetons JWT."""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import db

log = logging.getLogger("docbot.auth")

PBKDF2_ITERATIONS = 310_000
TOKEN_HOURS = 24
_bearer = HTTPBearer(auto_error=False)
_fallback_secret = secrets.token_urlsafe(48)


def _secret() -> str:
    secret = os.getenv("JWT_SECRET", "").strip()
    if not secret:
        log.warning("JWT_SECRET absent : secret temporaire utilisé (les sessions expirent au redémarrage).")
        return _fallback_secret
    return secret


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iterations, salt_b64, digest_b64 = stored.split("$")
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt_b64), int(iterations))
        return hmac.compare_digest(digest, base64.b64decode(digest_b64))
    except (ValueError, TypeError):
        return False


def create_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "iat": now, "exp": now + timedelta(hours=TOKEN_HOURS)}
    return jwt.encode(payload, _secret(), algorithm="HS256")


def _user_from_credentials(creds: HTTPAuthorizationCredentials | None) -> dict | None:
    if creds is None or creds.scheme.lower() != "bearer":
        return None
    try:
        payload = jwt.decode(creds.credentials, _secret(), algorithms=["HS256"])
        return db.get_user(int(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
    user = _user_from_credentials(creds)
    if not user:
        raise HTTPException(401, "Session expirée ou invalide. Veuillez vous reconnecter.",
                            headers={"WWW-Authenticate": "Bearer"})
    return user


def optional_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict | None:
    return _user_from_credentials(creds)
