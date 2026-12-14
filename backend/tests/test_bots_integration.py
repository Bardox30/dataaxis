"""
@date        2026-07-08
@area        tests
@reason      Verificar el ciclo de vida de bots contra la API HTTP real (BD real, sin mocks) —
             en particular el aislamiento por usuario (bug de IDOR corregido en api/v1/bots.py)
             y las transiciones de estado stopped/active/paused/error.
@summary     Usa httpx.AsyncClient contra la app real (sin lifespan) + la BD Postgres/TimescaleDB
             de desarrollo ya levantada. Cada test crea usuarios/bots propios con emails únicos y
             los limpia al final -- no toca los datos reales de Joel.
@author      DataAxis
"""
import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from backend.db import AsyncSessionLocal
from backend.main import app
from backend.models.bot import Bot, BotStrategy
from backend.models.trade import Trade
from backend.models.user import User

pytestmark = pytest.mark.asyncio(loop_scope="module")

API = "/api/v1"


async def _delete_user_and_data(email: str) -> None:
    async with AsyncSessionLocal() as db:
        user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if not user:
            return
        bots = (await db.execute(select(Bot).where(Bot.user_id == user.id))).scalars().all()
        for bot in bots:
            await db.execute(delete(Trade).where(Trade.bot_id == bot.id))
            await db.execute(delete(BotStrategy).where(BotStrategy.bot_id == bot.id))
            await db.delete(bot)
        await db.delete(user)
        await db.commit()


@pytest_asyncio.fixture(loop_scope="module")
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture(loop_scope="module")
async def user_a(client):
    email = f"itest_a_{uuid.uuid4().hex[:10]}@test.com"
    resp = await client.post(f"{API}/auth/register", json={"email": email, "password": "Test1234!"})
    assert resp.status_code == 201, resp.text
    token = resp.json()["access_token"]
    yield {"email": email, "headers": {"Authorization": f"Bearer {token}"}}
    await _delete_user_and_data(email)


@pytest_asyncio.fixture(loop_scope="module")
async def user_b(client):
    email = f"itest_b_{uuid.uuid4().hex[:10]}@test.com"
    resp = await client.post(f"{API}/auth/register", json={"email": email, "password": "Test1234!"})
    assert resp.status_code == 201, resp.text
    token = resp.json()["access_token"]
    yield {"email": email, "headers": {"Authorization": f"Bearer {token}"}}
    await _delete_user_and_data(email)


def _bot_payload(**overrides):
    payload = dict(
        name="Integration Test Bot",
        platform="binance",
        symbol="btcusdt",
        mode="SIMULATED",
        aggregation_mode="ANY",
        tick_interval_sec=3600,   # alto para que el loop no vuelva a tickear durante el test
    )
    payload.update(overrides)
    return payload


async def _create_bot(client, user, **overrides) -> dict:
    resp = await client.post(f"{API}/bots", json=_bot_payload(**overrides), headers=user["headers"])
    assert resp.status_code == 201, resp.text
    return resp.json()


# ── Autenticación ────────────────────────────────────────────────────────────

async def test_unauthenticated_request_returns_401(client):
    resp = await client.get(f"{API}/bots")
    assert resp.status_code in (401, 403)   # HTTPBearer sin credenciales → 403; token inválido → 401


# ── CRUD básico y símbolo en mayúsculas ───────────────────────────────────────

async def test_create_and_get_own_bot(client, user_a):
    bot = await _create_bot(client, user_a, symbol="btcusdt")
    assert bot["symbol"] == "BTCUSDT"
    assert bot["status"] == "stopped"
    assert bot["is_running"] is False

    resp = await client.get(f"{API}/bots/{bot['id']}", headers=user_a["headers"])
    assert resp.status_code == 200
    assert resp.json()["id"] == bot["id"]


async def test_get_nonexistent_bot_returns_404(client, user_a):
    resp = await client.get(f"{API}/bots/{uuid.uuid4()}", headers=user_a["headers"])
    assert resp.status_code == 404


async def test_create_bot_invalid_mode_returns_400(client, user_a):
    resp = await client.post(
        f"{API}/bots", json=_bot_payload(mode="BOGUS"), headers=user_a["headers"]
    )
    assert resp.status_code == 400


async def test_create_bot_invalid_aggregation_mode_returns_400(client, user_a):
    resp = await client.post(
        f"{API}/bots", json=_bot_payload(aggregation_mode="BOGUS"), headers=user_a["headers"]
    )
    assert resp.status_code == 400


async def test_list_bots_only_shows_own(client, user_a, user_b):
    bot_a = await _create_bot(client, user_a, name="Bot de A")
    bot_b = await _create_bot(client, user_b, name="Bot de B")

    resp_a = await client.get(f"{API}/bots", headers=user_a["headers"])
    ids_a  = {b["id"] for b in resp_a.json()}
    assert bot_a["id"] in ids_a
    assert bot_b["id"] not in ids_a


# ── Aislamiento por usuario (regresión IDOR) ──────────────────────────────────

async def test_cannot_get_other_users_bot(client, user_a, user_b):
    bot_b = await _create_bot(client, user_b)
    resp = await client.get(f"{API}/bots/{bot_b['id']}", headers=user_a["headers"])
    assert resp.status_code == 404


async def test_cannot_delete_other_users_bot(client, user_a, user_b):
    bot_b = await _create_bot(client, user_b)
    resp = await client.delete(f"{API}/bots/{bot_b['id']}", headers=user_a["headers"])
    assert resp.status_code == 404

    # el bot de B debe seguir existiendo, intacto
    still_there = await client.get(f"{API}/bots/{bot_b['id']}", headers=user_b["headers"])
    assert still_there.status_code == 200


@pytest.mark.parametrize("action", ["start", "pause", "resume", "stop"])
async def test_cannot_control_other_users_bot(client, user_a, user_b, action):
    bot_b = await _create_bot(client, user_b)
    resp = await client.post(f"{API}/bots/{bot_b['id']}/{action}", headers=user_a["headers"])
    assert resp.status_code == 404


async def test_cannot_see_other_users_trades(client, user_a, user_b):
    bot_b = await _create_bot(client, user_b)
    resp = await client.get(f"{API}/bots/{bot_b['id']}/trades", headers=user_a["headers"])
    assert resp.status_code == 404


async def test_cannot_see_other_users_status(client, user_a, user_b):
    bot_b = await _create_bot(client, user_b)
    resp = await client.get(f"{API}/bots/{bot_b['id']}/status", headers=user_a["headers"])
    assert resp.status_code == 404


async def test_cannot_add_strategy_to_other_users_bot(client, user_a, user_b):
    bot_b = await _create_bot(client, user_b)
    resp = await client.post(
        f"{API}/bots/{bot_b['id']}/strategies/{uuid.uuid4()}", headers=user_a["headers"]
    )
    assert resp.status_code == 404


async def test_cannot_remove_strategy_from_other_users_bot(client, user_a, user_b):
    bot_b = await _create_bot(client, user_b)
    resp = await client.delete(
        f"{API}/bots/{bot_b['id']}/strategies/{uuid.uuid4()}", headers=user_a["headers"]
    )
    assert resp.status_code == 404


# ── Máquina de estados vía HTTP real ──────────────────────────────────────────

async def test_full_lifecycle_stopped_active_paused_active_stopped(client, user_a):
    bot = await _create_bot(client, user_a)
    bot_id = bot["id"]
    headers = user_a["headers"]

    status = (await client.get(f"{API}/bots/{bot_id}/status", headers=headers)).json()
    assert status["db_status"]  == "stopped"
    assert status["is_running"] is False

    r = await client.post(f"{API}/bots/{bot_id}/start", headers=headers)
    assert r.status_code == 200 and r.json()["status"] == "active"
    status = (await client.get(f"{API}/bots/{bot_id}/status", headers=headers)).json()
    assert status["db_status"] == "active" and status["is_running"] is True

    r = await client.post(f"{API}/bots/{bot_id}/pause", headers=headers)
    assert r.status_code == 200 and r.json()["status"] == "paused"
    status = (await client.get(f"{API}/bots/{bot_id}/status", headers=headers)).json()
    assert status["db_status"] == "paused" and status["is_running"] is True   # sigue "corriendo", solo pausado

    r = await client.post(f"{API}/bots/{bot_id}/resume", headers=headers)
    assert r.status_code == 200 and r.json()["status"] == "active"

    r = await client.post(f"{API}/bots/{bot_id}/stop", headers=headers)
    assert r.status_code == 200 and r.json()["status"] == "stopped"
    status = (await client.get(f"{API}/bots/{bot_id}/status", headers=headers)).json()
    assert status["db_status"] == "stopped" and status["is_running"] is False


async def test_start_idempotent_reports_consistent_status(client, user_a):
    bot = await _create_bot(client, user_a)
    headers = user_a["headers"]

    r1 = await client.post(f"{API}/bots/{bot['id']}/start", headers=headers)
    r2 = await client.post(f"{API}/bots/{bot['id']}/start", headers=headers)   # no-op, ya corriendo
    assert r1.json()["status"] == "active"
    assert r2.json()["status"] == "active"   # no debe mentir aunque sea no-op

    await client.post(f"{API}/bots/{bot['id']}/stop", headers=headers)


async def test_pause_without_start_returns_400(client, user_a):
    bot = await _create_bot(client, user_a)
    resp = await client.post(f"{API}/bots/{bot['id']}/pause", headers=user_a["headers"])
    assert resp.status_code == 400


async def test_resume_without_start_returns_400(client, user_a):
    bot = await _create_bot(client, user_a)
    resp = await client.post(f"{API}/bots/{bot['id']}/resume", headers=user_a["headers"])
    assert resp.status_code == 400


async def test_stop_without_start_is_idempotent_200(client, user_a):
    bot = await _create_bot(client, user_a)
    resp = await client.post(f"{API}/bots/{bot['id']}/stop", headers=user_a["headers"])
    assert resp.status_code == 200
    assert resp.json()["status"] == "stopped"


async def test_delete_running_bot_stops_it_first(client, user_a):
    bot = await _create_bot(client, user_a)
    headers = user_a["headers"]
    await client.post(f"{API}/bots/{bot['id']}/start", headers=headers)

    resp = await client.delete(f"{API}/bots/{bot['id']}", headers=headers)
    assert resp.status_code == 204

    resp = await client.get(f"{API}/bots/{bot['id']}", headers=headers)
    assert resp.status_code == 404


async def test_delete_bot_with_trade_history_returns_409(client, user_a):
    bot = await _create_bot(client, user_a)
    headers = user_a["headers"]

    async with AsyncSessionLocal() as db:
        db.add(Trade(
            bot_id=uuid.UUID(bot["id"]), symbol="BTCUSDT", side="BUY", quantity=0.001,
            price=67000.0, order_id="sim_test", order_type="MARKET", mode="SIMULATED",
            signals_json={},
        ))
        await db.commit()

    resp = await client.delete(f"{API}/bots/{bot['id']}", headers=headers)
    assert resp.status_code == 409

    # el bot debe seguir existiendo (rollback correcto)
    still_there = await client.get(f"{API}/bots/{bot['id']}", headers=headers)
    assert still_there.status_code == 200
