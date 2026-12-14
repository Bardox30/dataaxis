"""
@date        2026-06-28
@area        connector
@reason      Las credenciales de API nunca deben guardarse en texto plano en la BD
@summary     AES-256-GCM encrypt/decrypt usando la SECRET_KEY de la app como material de clave
@author      DataAxis
"""
import base64
import hashlib
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def _key() -> bytes:
    from ..config import settings
    # SHA-256 del secret_key garantiza exactamente 32 bytes para AES-256
    return hashlib.sha256(settings.secret_key.encode()).digest()


def encrypt(plaintext: str) -> str:
    """Retorna base64(nonce‖ciphertext). El nonce de 12 bytes va prepended."""
    aesgcm = AESGCM(_key())
    nonce  = os.urandom(12)
    ct     = aesgcm.encrypt(nonce, plaintext.encode(), None)
    return base64.b64encode(nonce + ct).decode()


def decrypt(token: str) -> str:
    aesgcm = AESGCM(_key())
    raw    = base64.b64decode(token)
    nonce, ct = raw[:12], raw[12:]
    return aesgcm.decrypt(nonce, ct, None).decode()
