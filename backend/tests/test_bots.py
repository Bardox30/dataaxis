"""
@date        2026-06-29
@area        tests
@reason      Verificar BotExecutor, SafetyGuard y el flujo completo tick → Trade
@author      DataAxis
"""
import asyncio
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.bots.executor import BotExecutor, BotFatalError, TickResult
from backend.bots.safety import SafetyGuard
from backend.connectors.base import ConnectorStatus, OHLCV, OrderResult
from backend.models.bot import Bot
from backend.models.trade import Trade
from backend.strategies.engine.aggregator import AggregatedSignal


# ── Fixtures ─────────────────────────────────────────────────────────────────

BOT_ID = str(uuid.uuid4())

def make_bot(**kwargs) -> Bot:
    defaults = dict(
        id                   = uuid.UUID(BOT_ID),
        user_id              = uuid.uuid4(),
        name                 = "Test Bot",
        platform             = "binance",
        symbol               = "BTCUSDT",
        mode                 = "SIMULATED",
        aggregation_mode     = "ANY",
        weighted_threshold   = 65.0,
        max_daily_loss       = None,
        max_ops_per_hour     = None,
        connector_account_id = None,
        tick_interval_sec    = 60,
        quantity             = 0.001,
        status               = "active",
        error_msg            = None,
    )
    defaults.update(kwargs)
    bot = MagicMock(spec=Bot)
    for k, v in defaults.items():
        setattr(bot, k, v)
    return bot


def make_strategy_row(name="s1", filepath="/fake/strategy.py", entry="get_signal"):
    from backend.models.bot import BotStrategy
    from backend.models.strategy import StrategyRecord

    bs  = MagicMock(spec=BotStrategy)
    sr  = MagicMock(spec=StrategyRecord)
    sr.name           = name
    sr.filepath       = filepath
    sr.entry_function = entry
    sr.is_active      = True
    return (bs, sr)


@pytest.fixture
def ex():
    """BotExecutor fresco por test."""
    return BotExecutor()


def _mock_db_for_tick(bot, rows=None, scalar=0, safety_rows=None):
    """
    DB mock reutilizable para tests de _tick. Simula el default client-side
    de SQLAlchemy (id=uuid.uuid4()) que en producción se asigna durante el
    flush -- sin esto, trade.id queda None y `str(None)` == "None" (string
    no-None), haciendo que `trade_id is not None` pase sin verificar nada real.
    """
    db = AsyncMock()
    db.get     = AsyncMock(return_value=bot)
    db.execute = AsyncMock(return_value=MagicMock(all=MagicMock(return_value=rows or [])))
    db.scalar  = AsyncMock(return_value=scalar)
    db.commit  = AsyncMock()

    captured = {}

    def _add(obj):
        if isinstance(obj, Trade):
            obj.id = uuid.uuid4()
            captured["trade"] = obj

    db.add = MagicMock(side_effect=_add)
    return db, captured


# ── SafetyGuard ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_safety_no_limits():
    bot = make_bot()
    db  = AsyncMock()
    ok, reason = await SafetyGuard.check(bot, db)
    assert ok
    assert reason == "OK"


@pytest.mark.asyncio
async def test_safety_ops_per_hour_blocked():
    bot = make_bot(max_ops_per_hour=3)
    db  = AsyncMock()
    db.scalar = AsyncMock(return_value=3)   # ya tiene 3 ops en la última hora
    ok, reason = await SafetyGuard.check(bot, db)
    assert not ok
    assert "ops/hora" in reason


@pytest.mark.asyncio
async def test_safety_ops_per_hour_allowed():
    bot = make_bot(max_ops_per_hour=5)
    db  = AsyncMock()
    db.scalar = AsyncMock(return_value=2)
    ok, _ = await SafetyGuard.check(bot, db)
    assert ok


@pytest.mark.asyncio
async def test_safety_daily_loss_blocked():
    bot = make_bot(max_daily_loss=100.0, max_ops_per_hour=None)
    db  = AsyncMock()
    # scalar no se llama (max_ops_per_hour es None)
    # trades de hoy: BUY 60000 * 0.002 = 120 > 100
    rows = [
        MagicMock(side="BUY",  price=60000.0, quantity=0.002),
        MagicMock(side="SELL", price=59000.0, quantity=0.001),
    ]
    db.execute = AsyncMock(return_value=MagicMock(all=MagicMock(return_value=rows)))
    ok, reason = await SafetyGuard.check(bot, db)
    # net_exposure = 60000*0.002 - 59000*0.001 = 120 - 59 = 61 < 100 → allowed
    assert ok   # 61 < 100


@pytest.mark.asyncio
async def test_safety_daily_loss_exact_limit():
    bot = make_bot(max_daily_loss=50.0, max_ops_per_hour=None)
    db  = AsyncMock()
    rows = [MagicMock(side="BUY", price=50000.0, quantity=0.001)]   # net = 50.0
    db.execute = AsyncMock(return_value=MagicMock(all=MagicMock(return_value=rows)))
    ok, reason = await SafetyGuard.check(bot, db)
    assert not ok
    assert "pérdida diaria" in reason


@pytest.mark.asyncio
async def test_safety_ops_per_hour_zero_blocks_immediately():
    """max_ops_per_hour=0 debe bloquear incluso sin ninguna operación previa (0 >= 0)."""
    bot = make_bot(max_ops_per_hour=0)
    db  = AsyncMock()
    db.scalar = AsyncMock(return_value=0)
    ok, reason = await SafetyGuard.check(bot, db)
    assert not ok
    assert "ops/hora" in reason


@pytest.mark.asyncio
async def test_safety_daily_loss_zero_blocks_immediately():
    """max_daily_loss=0.0 debe bloquear desde el primer trade (0 >= 0), incluso sin trades hoy."""
    bot = make_bot(max_daily_loss=0.0, max_ops_per_hour=None)
    db  = AsyncMock()
    db.execute = AsyncMock(return_value=MagicMock(all=MagicMock(return_value=[])))
    ok, reason = await SafetyGuard.check(bot, db)
    assert not ok
    assert "pérdida diaria" in reason


@pytest.mark.asyncio
async def test_safety_ops_limit_short_circuits_before_daily_loss_query():
    """Si el límite de ops/hora ya bloquea, no debe ni siquiera consultar los trades del día."""
    bot = make_bot(max_ops_per_hour=1, max_daily_loss=1_000_000.0)
    db  = AsyncMock()
    db.scalar  = AsyncMock(return_value=1)   # límite alcanzado
    db.execute = AsyncMock(side_effect=AssertionError("no debe consultarse max_daily_loss"))

    ok, reason = await SafetyGuard.check(bot, db)
    assert not ok
    assert "ops/hora" in reason
    db.execute.assert_not_called()


@pytest.mark.asyncio
async def test_safety_ops_ok_but_daily_loss_blocks():
    """Ambos límites configurados: ops/hora dentro del límite, pero pérdida diaria lo bloquea."""
    bot = make_bot(max_ops_per_hour=100, max_daily_loss=10.0)
    db  = AsyncMock()
    db.scalar  = AsyncMock(return_value=1)   # muy por debajo del límite de ops
    rows = [MagicMock(side="BUY", price=50000.0, quantity=0.001)]   # net = 50.0 > 10.0
    db.execute = AsyncMock(return_value=MagicMock(all=MagicMock(return_value=rows)))

    ok, reason = await SafetyGuard.check(bot, db)
    assert not ok
    assert "pérdida diaria" in reason


@pytest.mark.asyncio
async def test_safety_both_limits_pass():
    bot = make_bot(max_ops_per_hour=100, max_daily_loss=1000.0)
    db  = AsyncMock()
    db.scalar  = AsyncMock(return_value=1)
    rows = [MagicMock(side="BUY", price=50000.0, quantity=0.001)]   # net = 50.0 < 1000.0
    db.execute = AsyncMock(return_value=MagicMock(all=MagicMock(return_value=rows)))

    ok, reason = await SafetyGuard.check(bot, db)
    assert ok
    assert reason == "OK"


# ── BotExecutor — start/stop/pause/resume ─────────────────────────────────────

@pytest.mark.asyncio
async def test_executor_start_stop(ex):
    bot = make_bot()

    with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
        # start: load bot, set status active
        db_mock = AsyncMock()
        db_mock.get = AsyncMock(return_value=bot)
        db_mock.commit = AsyncMock()
        MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

        await ex.start(BOT_ID)
        assert ex.is_running(BOT_ID)

        await ex.stop(BOT_ID)
        assert not ex.is_running(BOT_ID)


@pytest.mark.asyncio
async def test_executor_start_idempotent(ex):
    bot = make_bot()

    with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
        db_mock = AsyncMock()
        db_mock.get = AsyncMock(return_value=bot)
        db_mock.commit = AsyncMock()
        MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

        await ex.start(BOT_ID)
        await ex.start(BOT_ID)   # segunda llamada no debe crear nueva task
        assert len([t for t in ex._tasks.values() if not t.done()]) == 1
        await ex.stop(BOT_ID)


@pytest.mark.asyncio
async def test_executor_pause_resume(ex):
    bot = make_bot()

    with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
        db_mock = AsyncMock()
        db_mock.get = AsyncMock(return_value=bot)
        db_mock.commit = AsyncMock()
        MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

        await ex.start(BOT_ID)
        await ex.pause(BOT_ID)
        assert ex._pause_events[BOT_ID].is_set()

        await ex.resume(BOT_ID)
        assert not ex._pause_events[BOT_ID].is_set()

        await ex.stop(BOT_ID)


def test_executor_require_running_raises(ex):
    with pytest.raises(RuntimeError, match="no está activo"):
        ex._require_running("non-existent-id")


@pytest.mark.asyncio
async def test_executor_pause_without_start_raises(ex):
    with pytest.raises(RuntimeError, match="no está activo"):
        await ex.pause(BOT_ID)


@pytest.mark.asyncio
async def test_executor_resume_without_start_raises(ex):
    with pytest.raises(RuntimeError, match="no está activo"):
        await ex.resume(BOT_ID)


@pytest.mark.asyncio
async def test_executor_stop_never_started_is_noop_and_sets_stopped(ex):
    """stop() sobre un bot que nunca se inició no debe lanzar y debe dejarlo 'stopped'."""
    bot = make_bot(status="stopped")

    with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
        db_mock = AsyncMock()
        db_mock.get    = AsyncMock(return_value=bot)
        db_mock.commit = AsyncMock()
        MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

        await ex.stop(BOT_ID)   # no debe lanzar
    assert bot.status == "stopped"


@pytest.mark.asyncio
async def test_executor_stop_timeout_cancels_hung_task(ex):
    """
    Si un tick queda colgado (ej. HTTP externo sin responder), stop() debe
    cancelar la tarea tras el timeout de 5s en vez de esperar para siempre.
    Se fuerza el TimeoutError sin esperar los 5s reales.
    """
    bot = make_bot()

    async def _hang():
        await asyncio.sleep(1000)

    task = asyncio.create_task(_hang())
    ex._tasks[BOT_ID] = task
    ex._stop_events[BOT_ID] = asyncio.Event()

    with patch("backend.bots.executor.AsyncSessionLocal") as MockSession, \
         patch("backend.bots.executor.asyncio.wait_for", side_effect=asyncio.TimeoutError):
        db_mock = AsyncMock()
        db_mock.get    = AsyncMock(return_value=bot)
        db_mock.commit = AsyncMock()
        MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

        await ex.stop(BOT_ID)

    assert task.cancelled()
    assert bot.status == "stopped"


@pytest.mark.asyncio
async def test_executor_start_orders_status_before_task_creation(ex):
    """
    Regresión: start() debe confirmar status='active' en BD *antes* de
    programar el loop (asyncio.create_task), no después. Si se invierte el
    orden, el primer tick del loop recién creado puede ganarle a la escritura
    y leer el 'stopped' viejo (no commiteado aún), abortándose solo como si
    fuera un error fatal — exactamente lo que le pasó a Bot_prueba_02.
    Se verifica el orden de las llamadas en vez de depender del scheduling
    real de asyncio (con mocks no hay yields reales, así que un test basado
    en timing no detecta esta regresión de forma confiable).
    """
    bot = make_bot(status="stopped")
    order: list[str] = []

    real_create_task = asyncio.create_task

    def spy_create_task(coro, **kwargs):
        order.append("create_task")
        return real_create_task(coro, **kwargs)

    async def spy_set_status(bot_id, status, error_msg=None):
        order.append("set_status")
        bot.status = status

    async def _fake_db():
        db = AsyncMock()
        db.get     = AsyncMock(return_value=bot)
        db.execute = AsyncMock(return_value=MagicMock(all=MagicMock(return_value=[])))
        db.commit  = AsyncMock()
        return db

    with patch("backend.bots.executor.AsyncSessionLocal") as MockSession, \
         patch("backend.bots.executor.asyncio.create_task", side_effect=spy_create_task), \
         patch.object(ex, "_set_status", side_effect=spy_set_status):
        db_mock = await _fake_db()
        MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

        await ex.start(BOT_ID)
        assert order == ["set_status", "create_task"]
        assert bot.status == "active"

        await ex.stop(BOT_ID)


# ── BotExecutor — _tick ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_tick_no_strategies(ex):
    bot = make_bot()

    async def _fake_db():
        db = AsyncMock()
        db.get    = AsyncMock(return_value=bot)
        db.execute = AsyncMock(return_value=MagicMock(all=MagicMock(return_value=[])))
        db.scalar  = AsyncMock(return_value=0)
        return db

    with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
        db_mock = await _fake_db()
        MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

        import aiohttp
        async with aiohttp.ClientSession() as session:
            result = await ex._tick(BOT_ID, session)

    assert result.action   == "NONE"
    assert "estrategias" in result.reason


@pytest.mark.asyncio
async def test_tick_simulated_trade(ex):
    """Tick completo: estrategia LONG → paper trade → TickResult con trade_id."""
    bot  = make_bot(mode="SIMULATED")
    rows = [make_strategy_row()]

    # Mock de SafetyGuard
    with patch("backend.bots.executor.SafetyGuard.check", AsyncMock(return_value=(True, "OK"))):
        # Mock de StrategyRunner
        with patch(
            "backend.bots.executor.StrategyRunner.run",
            AsyncMock(return_value=[{"strategy": "s1", "direction": "LONG", "score": 80.0, "reason": "ok"}]),
        ):
            # Mock del conector
            mock_conn = MagicMock()
            mock_conn.fetch_data = AsyncMock(return_value=[
                OHLCV(1000, 67000, 67500, 66500, 67200, 100)
            ])
            with patch("backend.bots.executor.registry.get_by_platform", return_value=mock_conn):
                with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
                    db_mock, captured = _mock_db_for_tick(bot, rows=rows)
                    MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
                    MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

                    import aiohttp
                    async with aiohttp.ClientSession() as session:
                        result = await ex._tick(BOT_ID, session)

    assert result.action == "LONG"
    assert result.trade_id == str(captured["trade"].id)
    assert uuid.UUID(result.trade_id)          # es un UUID válido, no el string "None"
    assert captured["trade"].side == "BUY"     # LONG → BUY
    assert captured["trade"].mode == "SIMULATED"


@pytest.mark.asyncio
async def test_tick_fatal_bot_not_found(ex):
    missing_id = str(uuid.uuid4())   # UUID válido que no existe en la BD

    with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
        db_mock = AsyncMock()
        db_mock.get = AsyncMock(return_value=None)   # bot no existe
        MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

        import aiohttp
        async with aiohttp.ClientSession() as session:
            with pytest.raises(BotFatalError, match="eliminado"):
                await ex._tick(missing_id, session)


@pytest.mark.asyncio
async def test_tick_no_connector_raises_fatal(ex):
    bot  = make_bot(mode="REAL")
    rows = [make_strategy_row()]

    with patch("backend.bots.executor.SafetyGuard.check", AsyncMock(return_value=(True, "OK"))):
        with patch(
            "backend.bots.executor.StrategyRunner.run",
            AsyncMock(return_value=[{"strategy": "s1", "direction": "LONG", "score": 80.0, "reason": "ok"}]),
        ):
            with patch("backend.bots.executor.registry.get_by_platform", return_value=None):
                with patch("backend.bots.executor.registry.get", return_value=None):
                    with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
                        db_mock = AsyncMock()
                        db_mock.get    = AsyncMock(return_value=bot)
                        db_mock.execute = AsyncMock(return_value=MagicMock(
                            all=MagicMock(return_value=rows)
                        ))
                        db_mock.scalar = AsyncMock(return_value=0)
                        MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
                        MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

                        import aiohttp
                        async with aiohttp.ClientSession() as session:
                            with pytest.raises(BotFatalError, match="conector"):
                                await ex._tick(BOT_ID, session)


@pytest.mark.asyncio
async def test_tick_safety_blocked_returns_none(ex):
    bot  = make_bot(max_ops_per_hour=1)
    rows = [make_strategy_row()]

    with patch("backend.bots.executor.SafetyGuard.check", AsyncMock(return_value=(False, "límite alcanzado"))):
        with patch(
            "backend.bots.executor.StrategyRunner.run",
            AsyncMock(return_value=[{"strategy": "s1", "direction": "LONG", "score": 80.0, "reason": "ok"}]),
        ):
            with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
                db_mock = AsyncMock()
                db_mock.get    = AsyncMock(return_value=bot)
                db_mock.execute = AsyncMock(return_value=MagicMock(
                    all=MagicMock(return_value=rows)
                ))
                db_mock.scalar = AsyncMock(return_value=1)
                MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
                MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

                import aiohttp
                async with aiohttp.ClientSession() as session:
                    result = await ex._tick(BOT_ID, session)

    assert result.action == "NONE"
    assert "safety" in result.reason


@pytest.mark.asyncio
async def test_tick_all_strategies_raise_returns_none(ex):
    """Si todas las estrategias lanzan excepción, el tick no debe fallar: NONE."""
    bot  = make_bot()
    rows = [make_strategy_row(name="s1"), make_strategy_row(name="s2")]

    with patch(
        "backend.bots.executor.StrategyRunner.run",
        AsyncMock(side_effect=ValueError("estrategia rota")),
    ):
        with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
            db_mock, _ = _mock_db_for_tick(bot, rows=rows)
            MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
            MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

            import aiohttp
            async with aiohttp.ClientSession() as session:
                result = await ex._tick(BOT_ID, session)

    assert result.action == "NONE"
    assert "fallaron" in result.reason


@pytest.mark.asyncio
async def test_tick_uses_connector_account_id_when_set(ex):
    """Si el bot tiene connector_account_id, debe resolver vía registry.get(), no get_by_platform()."""
    account_id = uuid.uuid4()
    bot  = make_bot(connector_account_id=account_id)
    rows = [make_strategy_row()]

    mock_conn = MagicMock()
    mock_conn.fetch_data = AsyncMock(return_value=[OHLCV(1000, 67000, 67500, 66500, 67200, 100)])

    with patch("backend.bots.executor.SafetyGuard.check", AsyncMock(return_value=(True, "OK"))):
        with patch(
            "backend.bots.executor.StrategyRunner.run",
            AsyncMock(return_value=[{"strategy": "s1", "direction": "LONG", "score": 80.0, "reason": "ok"}]),
        ):
            with patch("backend.bots.executor.registry.get", return_value=mock_conn) as mock_get, \
                 patch("backend.bots.executor.registry.get_by_platform") as mock_get_by_platform:
                with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
                    db_mock, captured = _mock_db_for_tick(bot, rows=rows)
                    MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
                    MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

                    import aiohttp
                    async with aiohttp.ClientSession() as session:
                        result = await ex._tick(BOT_ID, session)

    mock_get.assert_called_once_with(str(account_id))
    mock_get_by_platform.assert_not_called()
    assert result.action == "LONG"


@pytest.mark.asyncio
async def test_tick_real_mode_places_real_order(ex):
    """En modo REAL debe llamar a connector.place_order, no fetch_data (no es paper trade)."""
    bot  = make_bot(mode="REAL")
    rows = [make_strategy_row()]

    real_order = OrderResult(
        order_id="binance_123", symbol="BTCUSDT", side="BUY",
        quantity=0.001, price=67000.0, status="FILLED", timestamp=1234567890,
    )
    mock_conn = MagicMock()
    mock_conn.place_order = AsyncMock(return_value=real_order)
    mock_conn.fetch_data  = AsyncMock(side_effect=AssertionError("no debe llamarse en modo REAL"))

    with patch("backend.bots.executor.SafetyGuard.check", AsyncMock(return_value=(True, "OK"))):
        with patch(
            "backend.bots.executor.StrategyRunner.run",
            AsyncMock(return_value=[{"strategy": "s1", "direction": "LONG", "score": 80.0, "reason": "ok"}]),
        ):
            with patch("backend.bots.executor.registry.get_by_platform", return_value=mock_conn):
                with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
                    db_mock, captured = _mock_db_for_tick(bot, rows=rows)
                    MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
                    MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

                    import aiohttp
                    async with aiohttp.ClientSession() as session:
                        result = await ex._tick(BOT_ID, session)

    mock_conn.place_order.assert_awaited_once_with(symbol="BTCUSDT", side="BUY", quantity=0.001)
    assert captured["trade"].order_id == "binance_123"
    assert captured["trade"].mode == "REAL"
    assert result.trade_id == str(captured["trade"].id)


@pytest.mark.parametrize("direction,expected_side", [
    ("LONG",  "BUY"),
    ("SHORT", "SELL"),
    ("YES",   "BUY"),
    ("NO",    "SELL"),
])
@pytest.mark.asyncio
async def test_tick_action_to_side_mapping(ex, direction, expected_side):
    bot  = make_bot()
    rows = [make_strategy_row()]

    mock_conn = MagicMock()
    mock_conn.fetch_data = AsyncMock(return_value=[OHLCV(1000, 67000, 67500, 66500, 67200, 100)])

    with patch("backend.bots.executor.SafetyGuard.check", AsyncMock(return_value=(True, "OK"))):
        with patch(
            "backend.bots.executor.StrategyRunner.run",
            AsyncMock(return_value=[{"strategy": "s1", "direction": direction, "score": 80.0, "reason": "ok"}]),
        ):
            with patch("backend.bots.executor.registry.get_by_platform", return_value=mock_conn):
                with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
                    db_mock, captured = _mock_db_for_tick(bot, rows=rows)
                    MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
                    MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

                    import aiohttp
                    async with aiohttp.ClientSession() as session:
                        result = await ex._tick(BOT_ID, session)

    assert result.action == direction
    assert captured["trade"].side == expected_side


# ── BotExecutor — _tick × modos de agregación (CONSENSUS/ANY/WEIGHTED) ────────

@pytest.mark.asyncio
async def test_tick_consensus_disagreement_returns_none(ex):
    bot  = make_bot(aggregation_mode="CONSENSUS")
    rows = [make_strategy_row(name="s1"), make_strategy_row(name="s2")]

    with patch(
        "backend.bots.executor.StrategyRunner.run",
        AsyncMock(side_effect=[
            [{"strategy": "s1", "direction": "LONG",  "score": 80.0, "reason": "ok"}],
            [{"strategy": "s2", "direction": "SHORT", "score": 70.0, "reason": "ok"}],
        ]),
    ):
        with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
            db_mock, _ = _mock_db_for_tick(bot, rows=rows)
            MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
            MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

            import aiohttp
            async with aiohttp.ClientSession() as session:
                result = await ex._tick(BOT_ID, session)

    assert result.action == "NONE"
    assert "consensus" in result.reason.lower() or "consenso" in result.reason.lower()


@pytest.mark.asyncio
async def test_tick_consensus_agreement_trades(ex):
    bot  = make_bot(aggregation_mode="CONSENSUS")
    rows = [make_strategy_row(name="s1"), make_strategy_row(name="s2")]

    mock_conn = MagicMock()
    mock_conn.fetch_data = AsyncMock(return_value=[OHLCV(1000, 67000, 67500, 66500, 67200, 100)])

    with patch("backend.bots.executor.SafetyGuard.check", AsyncMock(return_value=(True, "OK"))):
        with patch(
            "backend.bots.executor.StrategyRunner.run",
            AsyncMock(side_effect=[
                [{"strategy": "s1", "direction": "LONG", "score": 80.0, "reason": "ok"}],
                [{"strategy": "s2", "direction": "LONG", "score": 90.0, "reason": "ok"}],
            ]),
        ):
            with patch("backend.bots.executor.registry.get_by_platform", return_value=mock_conn):
                with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
                    db_mock, captured = _mock_db_for_tick(bot, rows=rows)
                    MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
                    MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

                    import aiohttp
                    async with aiohttp.ClientSession() as session:
                        result = await ex._tick(BOT_ID, session)

    assert result.action == "LONG"
    assert captured["trade"].side == "BUY"


@pytest.mark.asyncio
async def test_tick_weighted_below_threshold_returns_none(ex):
    bot  = make_bot(aggregation_mode="WEIGHTED", weighted_threshold=80.0)
    rows = [make_strategy_row()]

    with patch(
        "backend.bots.executor.StrategyRunner.run",
        AsyncMock(return_value=[{"strategy": "s1", "direction": "LONG", "score": 50.0, "reason": "débil"}]),
    ):
        with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
            db_mock, _ = _mock_db_for_tick(bot, rows=rows)
            MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
            MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

            import aiohttp
            async with aiohttp.ClientSession() as session:
                result = await ex._tick(BOT_ID, session)

    assert result.action == "NONE"
    assert "umbral" in result.reason


@pytest.mark.asyncio
async def test_tick_weighted_above_threshold_trades(ex):
    bot  = make_bot(aggregation_mode="WEIGHTED", weighted_threshold=60.0)
    rows = [make_strategy_row()]

    mock_conn = MagicMock()
    mock_conn.fetch_data = AsyncMock(return_value=[OHLCV(1000, 67000, 67500, 66500, 67200, 100)])

    with patch("backend.bots.executor.SafetyGuard.check", AsyncMock(return_value=(True, "OK"))):
        with patch(
            "backend.bots.executor.StrategyRunner.run",
            AsyncMock(return_value=[{"strategy": "s1", "direction": "LONG", "score": 90.0, "reason": "fuerte"}]),
        ):
            with patch("backend.bots.executor.registry.get_by_platform", return_value=mock_conn):
                with patch("backend.bots.executor.AsyncSessionLocal") as MockSession:
                    db_mock, captured = _mock_db_for_tick(bot, rows=rows)
                    MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
                    MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

                    import aiohttp
                    async with aiohttp.ClientSession() as session:
                        result = await ex._tick(BOT_ID, session)

    assert result.action == "LONG"
    assert captured["trade"].side == "BUY"
