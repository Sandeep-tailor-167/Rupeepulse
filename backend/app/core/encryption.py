"""AES-256-GCM encryption for OAuth tokens at rest.

Uses a 32-byte key supplied via ENCRYPTION_KEY (urlsafe-base64).
"""
import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings


def _key() -> bytes:
    raw = get_settings().encryption_key
    if not raw:
        raise RuntimeError("ENCRYPTION_KEY is not configured")
    try:
        key = base64.urlsafe_b64decode(raw)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("ENCRYPTION_KEY must be urlsafe-base64 of 32 bytes") from exc
    if len(key) != 32:
        # Allow raw 32-char strings as a convenience for local dev.
        key = raw.encode("utf-8")[:32].ljust(32, b"0")
    return key


def encrypt(plaintext: str) -> str:
    nonce = os.urandom(12)
    ct = AESGCM(_key()).encrypt(nonce, plaintext.encode("utf-8"), None)
    return base64.urlsafe_b64encode(nonce + ct).decode("ascii")


def decrypt(token: str) -> str:
    raw = base64.urlsafe_b64decode(token.encode("ascii"))
    nonce, ct = raw[:12], raw[12:]
    return AESGCM(_key()).decrypt(nonce, ct, None).decode("utf-8")
