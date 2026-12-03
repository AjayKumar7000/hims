"""Encryption helpers.

* Field encryption: AES-256-GCM, with a key id stored next to each value so keys
  can be rotated (add a new key first in HIMS_DATA_KEYS; old keys still decrypt).
* Blind indexes: HMAC-SHA256 of a normalised value, so we can look up exact
  matches (e.g. UHID) without storing the plain value.
* File encryption (envelope): each file gets its own random key (DEK); the DEK
  is encrypted with the master key (KEK) and stored in the file header.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
from dataclasses import dataclass

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.core.config import get_settings

_PREFIX = "enc1"
_FILE_MAGIC = b"HIMSENC1"


class CryptoConfigError(RuntimeError):
    pass


@dataclass
class KeyRing:
    active_id: str
    keys: dict[str, bytes]


_lock = threading.Lock()
_ring: KeyRing | None = None
_dev_warning_shown = False


def _decode_key(raw: str) -> bytes:
    key = base64.b64decode(raw.strip())
    if len(key) != 32:
        raise CryptoConfigError("Each data key must be 32 bytes (base64 encoded).")
    return key


def _dev_key(name: str) -> bytes:
    """Deterministic key for development ONLY so a fresh checkout runs.

    Production refuses to start without real keys (see Settings.check_production_secrets).
    """
    global _dev_warning_shown
    if not _dev_warning_shown:
        import logging

        logging.getLogger("hims.crypto").warning(
            "Using built-in DEVELOPMENT encryption keys. Never use these with real patient data."
        )
        _dev_warning_shown = True
    return hashlib.sha256(f"hims-dev-only-{name}".encode()).digest()


def get_keyring() -> KeyRing:
    global _ring
    if _ring is not None:
        return _ring
    with _lock:
        if _ring is not None:
            return _ring
        s = get_settings()
        if s.data_keys:
            keys: dict[str, bytes] = {}
            active = None
            for part in s.data_keys.split(","):
                kid, _, raw = part.strip().partition(":")
                if not kid or not raw:
                    raise CryptoConfigError("HIMS_DATA_KEYS format is 'keyid:base64key,...'")
                keys[kid] = _decode_key(raw)
                active = active or kid
            _ring = KeyRing(active_id=active, keys=keys)  # type: ignore[arg-type]
        else:
            _ring = KeyRing(active_id="dev", keys={"dev": _dev_key("data")})
        return _ring


def _index_key() -> bytes:
    s = get_settings()
    return _decode_key(s.index_key) if s.index_key else _dev_key("index")


def reset_keys_for_tests() -> None:
    global _ring
    _ring = None


# --- Field encryption --------------------------------------------------------

def encrypt_str(plain: str) -> str:
    ring = get_keyring()
    nonce = os.urandom(12)
    ct = AESGCM(ring.keys[ring.active_id]).encrypt(nonce, plain.encode("utf-8"), None)
    return f"{_PREFIX}:{ring.active_id}:{base64.b64encode(nonce + ct).decode()}"


def decrypt_str(token: str) -> str:
    try:
        prefix, kid, payload = token.split(":", 2)
    except ValueError as e:
        raise CryptoConfigError("Value is not encrypted with HIMS format") from e
    if prefix != _PREFIX:
        raise CryptoConfigError("Unknown encryption format")
    ring = get_keyring()
    if kid not in ring.keys:
        raise CryptoConfigError(f"Encryption key '{kid}' is not configured")
    raw = base64.b64decode(payload)
    return AESGCM(ring.keys[kid]).decrypt(raw[:12], raw[12:], None).decode("utf-8")


class EncryptedText(TypeDecorator):
    """SQLAlchemy column type: stored encrypted, used as plain `str` in Python."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return encrypt_str(str(value))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return decrypt_str(value)


class EncryptedJSON(TypeDecorator):
    """JSON value stored encrypted."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return encrypt_str(json.dumps(value, ensure_ascii=False, default=str))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return json.loads(decrypt_str(value))


# --- Blind index ---------------------------------------------------------------

def normalise(value: str) -> str:
    return " ".join(value.lower().split())


def blind_index(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    return hmac.new(_index_key(), normalise(value).encode(), hashlib.sha256).hexdigest()


# --- File (envelope) encryption -------------------------------------------------

def encrypt_bytes(data: bytes) -> bytes:
    ring = get_keyring()
    dek = AESGCM.generate_key(bit_length=256)
    n1, n2 = os.urandom(12), os.urandom(12)
    wrapped = AESGCM(ring.keys[ring.active_id]).encrypt(n1, dek, None)
    header = json.dumps(
        {"kid": ring.active_id, "n1": base64.b64encode(n1).decode(),
         "wk": base64.b64encode(wrapped).decode(), "n2": base64.b64encode(n2).decode()}
    ).encode()
    body = AESGCM(dek).encrypt(n2, data, None)
    return _FILE_MAGIC + len(header).to_bytes(4, "big") + header + body


def decrypt_bytes(blob: bytes) -> bytes:
    if not blob.startswith(_FILE_MAGIC):
        raise CryptoConfigError("File is not HIMS-encrypted")
    hlen = int.from_bytes(blob[8:12], "big")
    header = json.loads(blob[12 : 12 + hlen])
    ring = get_keyring()
    kek = ring.keys.get(header["kid"])
    if kek is None:
        raise CryptoConfigError(f"Encryption key '{header['kid']}' is not configured")
    dek = AESGCM(kek).decrypt(base64.b64decode(header["n1"]), base64.b64decode(header["wk"]), None)
    return AESGCM(dek).decrypt(base64.b64decode(header["n2"]), blob[12 + hlen :], None)


# --- Misc -----------------------------------------------------------------------

def sha256_hex(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()


def random_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def generate_key_b64() -> str:
    return base64.b64encode(os.urandom(32)).decode()
