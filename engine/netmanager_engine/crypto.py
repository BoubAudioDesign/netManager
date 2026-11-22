"""Chiffrement des secrets, compatible avec ``sodium_crypto_secretbox`` côté PHP.

Format stocké : base64(nonce[24] || ciphertext). Clé : variable NM_SECRET_KEY (32 octets base64).
"""
from __future__ import annotations

import base64
import os

from nacl.secret import SecretBox


def _box() -> SecretBox:
    key = os.environ.get("NM_SECRET_KEY", "")
    if not key:
        raise RuntimeError("NM_SECRET_KEY n'est pas défini")
    return SecretBox(base64.b64decode(key))


def encrypt(plain: str) -> str:
    return base64.b64encode(bytes(_box().encrypt(plain.encode("utf-8")))).decode("ascii")


def decrypt(token: str | None) -> str:
    if not token:
        return ""
    return _box().decrypt(base64.b64decode(token)).decode("utf-8")
