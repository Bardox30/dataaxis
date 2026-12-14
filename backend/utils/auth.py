"""
@date        2026-06-29
@area        auth
@reason      Centralizar hashing de contraseñas y generación/validación de JWT
@summary     hash_password, verify_password (PBKDF2-HMAC-SHA256) + create_token / decode_token (HS256)
@author      DataAxis
"""
import base64
import hashlib
import hmac
import os
import uuid
from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt

from ..config import settings

_ITERATIONS = 260_000
_HASH_NAME  = "sha256"


def hash_password(plain: str) -> str:
    salt = os.urandom(16)
    dk   = hashlib.pbkdf2_hmac(_HASH_NAME, plain.encode(), salt, _ITERATIONS)
    return base64.b64encode(salt + dk).decode()


def verify_password(plain: str, stored: str) -> bool:
    raw    = base64.b64decode(stored.encode())
    salt   = raw[:16]
    dk_old = raw[16:]
    dk_new = hashlib.pbkdf2_hmac(_HASH_NAME, plain.encode(), salt, _ITERATIONS)
    return hmac.compare_digest(dk_old, dk_new)


def create_access_token(user_id: uuid.UUID) -> str:
    expire  = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_min)
    payload = {"sub": str(user_id), "exp": expire}
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> uuid.UUID:
    """Retorna el user_id del token o lanza ValueError si es inválido/expirado."""
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
        return uuid.UUID(payload["sub"])
    except (JWTError, KeyError, ValueError) as exc:
        raise ValueError("Token inválido o expirado") from exc
