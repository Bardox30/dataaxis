# DataAxis (Joel)

Contexto para retomar este proyecto con Claude Code. Léelo al inicio de cada sesión;
el detalle de cada cambio está en `CHANGELOG.md` (#001 a #022).

## Reglas de trabajo con Joel

- Responder siempre en español, con explicaciones breves y un ejemplo concreto por opción.
- Pedir permiso antes de cualquier cambio o edición. Actualizar `CHANGELOG.md` al
  terminar cada cambio.
- No afirmar que algo funciona sin ejecutarlo. Cambios de CSS/layout: verificarlos con
  un navegador real (Playwright), no solo razonando sobre las clases.
- Repositorio PÚBLICO: nunca versionar `.env`, claves de exchanges, la clave privada de
  la wallet ni direcciones de wallet. La clave privada va solo en `.env`
  (`POLYMARKET_PRIVATE_KEY`), nunca en la base de datos.

## Cómo levantarlo

```bash
cp .env.example .env              # completar SECRET_KEY (y la clave de Polymarket si se usa)
docker compose up -d db           # TimescaleDB en el puerto 5433 (5432 lo usa el PostgreSQL del sistema)
pip install -r requirements.txt && python -m alembic upgrade head
python -m uvicorn backend.main:app --port 8000
cd frontend && npm install && npm run dev        # http://localhost:5173
```

O con el lanzador: `python panel.py` (botones Iniciar / Apagar / Abrir panel web).
Logs del lanzador: `~/.local/share/dataaxis/logs/`. El login pide `email` + `password`.

## Estado (14/12/2026)

- Binance Futures: conector completo (HMAC, rate limiter, WebSocket, claves cifradas con
  AES-256-GCM en BD). Probado con una cuenta real; la API key necesita que la cuenta de
  Futures esté activada ANTES de crearla. El testnet antiguo de Futures ya no existe.
- Polymarket: lectura pública, trading con `py-clob-client` (EIP-712) y WebSocket.
  `scripts/derive_polymarket_creds.py` deriva las API keys L2 en local.
- Observabilidad: actividad de Polymarket, rondas UP/DOWN por cripto, gráfico en vivo
  (sondeo de `/ticker/price` cada 2 s, Binance no tiene velas de 1 s) y predicciones
  simuladas que se resuelven solas cuando cierra la ronda.
- Backtesting real: a 30 días `btc_03_bollinger_rsi` parecía la mejor; a 180 días da
  retorno negativo (sobreajuste). Ninguna de las 5 estrategias de ejemplo es
  consistentemente rentable.
- Pruebas: 176 (`python -m pytest backend/tests/`). Las 22 de
  `test_bots_integration.py` usan la BD real de desarrollo.

## Decisiones y lecciones

- Seguridad: cada endpoint con `{id}` debe validar que el recurso pertenece al usuario
  del JWT (`_get_owned_bot()` en `api/v1/bots.py`; 404 tanto si no existe como si es
  ajeno). Un IDOR así no lo detectan los tests unitarios con mocks, solo los de
  integración HTTP.
- Tests de integración: `httpx.AsyncClient` + `ASGITransport` sin lifespan, usuarios de
  prueba con email único que se limpian solos, y `loop_scope="module"` en pytest-asyncio
  (el engine async es un singleton atado al primer event loop).
- `BotExecutor.start()`: marcar `active` en BD ANTES de `asyncio.create_task`, o el primer
  tick lee el estado viejo y el bot cae a `error`.
- pydantic-settings no exporta `.env` a `os.environ`: leer siempre de `settings`.
- Lanzador: un solo ícono `.desktop` que abre `panel.py` (Joel rechazó tener dos). En KDE,
  tras editar un `.desktop` correr `kbuildsycoca6 --noincremental`. El panel llama a
  `raise_()` + `activateWindow()` para aparecer en primer plano.
- Si se agregan servicios, extender `launch.sh`/`stop.sh`, no el panel.

## Pendientes

- `api/v1/connectors.py`: `connect_account`, `disconnect_account` y `get_balance` no
  validan que la cuenta sea del usuario (mismo patrón IDOR que se corrigió en bots).
- Balance de Polymarket por API da $0 mientras la web muestra saldo: probablemente se
  consulta la EOA y no la wallet proxy.
- Kraken y TradingView siguen siendo stubs.
