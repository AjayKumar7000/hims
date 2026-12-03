"""Passwords, tokens, TOTP."""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import jwt
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings
from app.core.db import utcnow

# Argon2id with OWASP-recommended parameters.
_hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=2)
# A real hash of a random value, used to keep timing equal when a user is unknown.
_DUMMY_HASH = _hasher.hash(secrets.token_hex(16))

_COMMON_PASSWORDS: set[str] | None = None


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def _common_passwords() -> set[str]:
    global _COMMON_PASSWORDS
    if _COMMON_PASSWORDS is None:
        path = Path(__file__).with_name("common_passwords.txt")
        _COMMON_PASSWORDS = (
            {line.strip().lower() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}
            if path.exists()
            else set()
        )
    return _COMMON_PASSWORDS


def password_problems(password: str, *, min_length: int = 12, personal: list[str] | None = None) -> list[str]:
    """Return a list of human-readable reasons the password is too weak."""
    problems = []
    if len(password) < min_length:
        problems.append(f"Use at least {min_length} characters.")
    if len(password) > 128:
        problems.append("Use at most 128 characters.")
    classes = sum(
        [
            any(c.islower() for c in password),
            any(c.isupper() for c in password),
            any(c.isdigit() for c in password),
            any(not c.isalnum() for c in password),
        ]
    )
    if classes < 3:
        problems.append("Mix at least three of: lowercase, uppercase, numbers, symbols.")
    lowered = password.lower()
    if lowered in _common_passwords():
        problems.append("This password is too common.")
    for word in personal or []:
        if word and len(word) >= 4 and word.lower() in lowered:
            problems.append("Do not include your name, ID or email in the password.")
            break
    return problems


def generate_temp_password() -> str:
    # 16 chars from a URL-safe alphabet plus guaranteed character classes.
    return secrets.token_urlsafe(12) + "aA1!"


# --- JWT access tokens ----------------------------------------------------------

def _jwt_secret() -> str:
    s = get_settings()
    if s.jwt_secret:
        return s.jwt_secret
    return hashlib.sha256(b"hims-dev-only-jwt").hexdigest()


def create_token(subject: uuid.UUID, purpose: str, minutes: int, extra: dict | None = None) -> str:
    now = utcnow()
    payload = {
        "sub": str(subject),
        "purpose": purpose,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=minutes)).timestamp()),
        "jti": secrets.token_hex(8),
        "iss": "hims",
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, _jwt_secret(), algorithm="HS256")


def decode_token(token: str, purpose: str) -> dict | None:
    try:
        data = jwt.decode(token, _jwt_secret(), algorithms=["HS256"], issuer="hims")
    except jwt.PyJWTError:
        return None
    if data.get("purpose") != purpose:
        return None
    return data


# --- Refresh tokens (opaque, stored hashed) -----------------------------------------

def new_refresh_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(48)
    return raw, hashlib.sha256(raw.encode()).hexdigest()


def hash_refresh(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


# --- TOTP ---------------------------------------------------------------------------

def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(secret: str, account: str, issuer: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=account, issuer_name=issuer)


def verify_totp(secret: str, code: str, last_step: int | None) -> int | None:
    """Return the matched time-step (to block replay) or None if invalid."""
    code = "".join(ch for ch in code if ch.isdigit())
    if len(code) != 6:
        return None
    totp = pyotp.TOTP(secret)
    now = utcnow()
    for offset in (-1, 0, 1):  # allow ±30 s clock drift
        when: datetime = now + timedelta(seconds=30 * offset)
        step = totp.timecode(when)
        if last_step is not None and step <= last_step:
            continue
        if secrets.compare_digest(totp.at(when), code):
            return step
    return None


def new_backup_codes(n: int = 10) -> tuple[list[str], list[str]]:
    codes = [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}-{secrets.token_hex(2)}" for _ in range(n)]
    return codes, [hash_password(c) for c in codes]


def use_backup_code(code: str, hashes: list[str]) -> list[str] | None:
    """If the code matches, return the remaining hashes; otherwise None."""
    code = code.strip().lower()
    for i, h in enumerate(hashes):
        if verify_password(code, h):
            return hashes[:i] + hashes[i + 1 :]
    return None
