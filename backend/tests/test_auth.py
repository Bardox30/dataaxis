"""
@date        2026-06-29
@area        tests
@reason      Verificar hashing de contraseñas, generación/validación de JWT y la dependency get_current_user
@author      DataAxis
"""
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from backend.utils.auth import (
    create_access_token,
    decode_token,
    hash_password,
    verify_password,
)
from backend.api.deps import get_current_user
from backend.models.user import User


# ── hash_password / verify_password ──────────────────────────────────────────

def test_hash_is_not_plaintext():
    stored = hash_password("secret123")
    assert stored != "secret123"
    assert len(stored) > 20


def test_verify_correct_password():
    stored = hash_password("mypassword")
    assert verify_password("mypassword", stored) is True


def test_verify_wrong_password():
    stored = hash_password("mypassword")
    assert verify_password("wrong", stored) is False


def test_two_hashes_differ():
    """Dos hashes del mismo password deben ser distintos (salt aleatorio)."""
    h1 = hash_password("same")
    h2 = hash_password("same")
    assert h1 != h2


# ── create_access_token / decode_token ───────────────────────────────────────

def test_token_roundtrip():
    uid = uuid.uuid4()
    token = create_access_token(uid)
    assert decode_token(token) == uid


def test_decode_invalid_token_raises():
    with pytest.raises(ValueError, match="inválido"):
        decode_token("not.a.valid.jwt")


def test_decode_tampered_token_raises():
    uid   = uuid.uuid4()
    token = create_access_token(uid)
    parts = token.split(".")
    tampered = parts[0] + "." + parts[1] + ".invalidsignature"
    with pytest.raises(ValueError, match="inválido"):
        decode_token(tampered)


# ── get_current_user dependency ───────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_current_user_valid_token():
    uid  = uuid.uuid4()
    token = create_access_token(uid)

    user      = MagicMock(spec=User)
    user.id   = uid
    user.is_active = True

    db = AsyncMock()
    db.get = AsyncMock(return_value=user)

    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    result = await get_current_user(credentials=credentials, db=db)
    assert result is user


@pytest.mark.asyncio
async def test_get_current_user_invalid_token_raises_401():
    db          = AsyncMock()
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="bad.token")

    with pytest.raises(HTTPException) as exc_info:
        await get_current_user(credentials=credentials, db=db)

    assert exc_info.value.status_code == 401


@pytest.mark.asyncio
async def test_get_current_user_not_found_raises_401():
    uid   = uuid.uuid4()
    token = create_access_token(uid)

    db = AsyncMock()
    db.get = AsyncMock(return_value=None)

    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    with pytest.raises(HTTPException) as exc_info:
        await get_current_user(credentials=credentials, db=db)

    assert exc_info.value.status_code == 401


@pytest.mark.asyncio
async def test_get_current_user_inactive_raises_401():
    uid   = uuid.uuid4()
    token = create_access_token(uid)

    user           = MagicMock(spec=User)
    user.id        = uid
    user.is_active = False

    db = AsyncMock()
    db.get = AsyncMock(return_value=user)

    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    with pytest.raises(HTTPException) as exc_info:
        await get_current_user(credentials=credentials, db=db)

    assert exc_info.value.status_code == 401
