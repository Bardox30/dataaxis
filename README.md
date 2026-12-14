# DataAxis

Sistema de trading algorítmico multi-plataforma con bots en tiempo real, motor de backtesting y dashboard web.

## Stack

| Capa | Tecnología |
|---|---|
| Backend | FastAPI · SQLAlchemy 2.0 async · asyncpg |
| Base de datos | PostgreSQL 16 + TimescaleDB |
| Autenticación | JWT HS256 · PBKDF2-HMAC-SHA256 |
| Conectores | Binance Futures · Polymarket (CLOB) · Kraken y TradingView (stubs) |
| Frontend | React 19 · TypeScript · Vite 8 · Tailwind CSS v4 |
| Migraciones | Alembic |

---

## Estructura del proyecto

```
DataAxis/
├── backend/
│   ├── analytics/       # Precio en vivo, rondas UP/DOWN de Polymarket, predicciones, trades
│   ├── api/v1/          # Endpoints REST (auth, connectors, strategies, bots, backtesting, observability)
│   ├── bots/            # Executor + SafetyGuard
│   ├── backtesting/     # Engine + MetricsCalculator + HistoricalSession
│   ├── connectors/      # Binance + Polymarket + stubs Kraken/TradingView
│   ├── models/          # SQLAlchemy: User, ConnectorAccount, StrategyRecord, Bot, Trade, BacktestRun, Prediction
│   ├── strategies/      # Loader con AST scan + sandbox + Runner + Aggregator
│   └── utils/           # crypto AES-256-GCM, auth JWT, rate limiter token-bucket
├── frontend/
│   └── src/
│       ├── pages/       # Login, Dashboard, Bots, Estrategias, Conectores, Backtesting, Observabilidad
│       ├── services/    # Clientes axios por recurso
│       ├── hooks/       # useAuth
│       └── components/  # Layout, StatCard, PriceChart, PredictionPanel
├── alembic/             # Migraciones de BD
│   └── versions/
│       └── 0001 … 0006   # esquema, usuarios, testnet, passphrase, cascada, predicciones
├── docs/
│   ├── prompts/         # Prompts usados para diseñar el sistema y nuevas estrategias
│   └── estrategias-ejemplo/  # 5 estrategias BTC listas para subir
├── scripts/derive_polymarket_creds.py  # Deriva las API keys L2 de Polymarket (local)
├── launch.sh · stop.sh · panel.py      # Lanzador de escritorio (PySide6)
├── docker-compose.yml
└── requirements.txt
```

---

## Instalación

### Requisitos previos

- Python 3.12+
- Node.js 18+
- Docker + Docker Compose

### 1. Clonar y configurar variables de entorno

```bash
git clone <repo-url>
cd DataAxis
cp .env.example .env
```

Edita `.env` y completa los valores:

```env
SECRET_KEY=<genera con: python -c "import secrets; print(secrets.token_hex(32))">
DATABASE_URL=postgresql+asyncpg://dataaxis:dataaxis@localhost:5433/dataaxis
POLYMARKET_PRIVATE_KEY=<solo si usas Polymarket; nunca la subas al repo>
```

### 2. Levantar la base de datos

```bash
docker compose up -d db
```

Espera a que esté lista (unos segundos) y aplica las migraciones:

```bash
pip install -r requirements.txt
python -m alembic upgrade head
```

### 3. Iniciar el backend

```bash
uvicorn backend.main:app --reload
```

La API queda disponible en `http://localhost:8000`.  
Documentación interactiva: `http://localhost:8000/docs`

### 4. Iniciar el frontend

```bash
cd frontend
npm install
npm run dev
```

El dashboard queda en `http://localhost:5173`.

### Levantar todo con Docker Compose

```bash
docker compose up
```

Luego aplica las migraciones desde el host (una sola vez):

```bash
python -m alembic upgrade head
```

---

## Uso rápido

### 1. Crear cuenta e iniciar sesión

Abre `http://localhost:5173` y regístrate. El token JWT se guarda automáticamente.

### 2. Añadir un conector de Binance

Ve a **Conectores → Nuevo conector** e ingresa tus credenciales de Binance Futures. Pulsa **Conectar** para verificar la conexión.

> Para pruebas sin credenciales reales, los bots funcionan en modo `SIMULATED` sin conector activo si la plataforma coincide con algún conector ya activado.

### 3. Subir una estrategia

Ve a **Estrategias → Subir .py**. Las estrategias de ejemplo están en `docs/estrategias-ejemplo/`.

Una estrategia válida debe exponer una función asíncrona `get_signal` o `get_signals`:

```python
# Estructura mínima — get_signal
import aiohttp
from dataclasses import dataclass

@dataclass
class Signal:
    strategy:  str
    direction: str   # "LONG" | "SHORT" | "NONE"
    score:     float # 0–100
    reason:    str

async def get_signal(session: aiohttp.ClientSession) -> Signal | None:
    # ... tu lógica aquí
    return Signal(strategy="mi_estrategia", direction="LONG", score=75.0, reason="señal detectada")
```

El motor valida el código con un AST scan de seguridad y lo ejecuta en sandbox de 10s antes de guardarlo.

### 4. Crear y ejecutar un bot

Ve a **Bots → Nuevo bot**:
- Elige símbolo, modo (`SIMULATED` o `REAL`) y las estrategias a usar.
- Modos de agregación: `ANY` (cualquier señal activa), `CONSENSUS` (todas de acuerdo), `WEIGHTED` (score promedio ≥ umbral).

Pulsa **▶** para iniciar. El bot ejecuta ticks cada `tick_interval_sec` segundos.

### 5. Ejecutar un backtest

Ve a **Backtesting**, selecciona la estrategia, el período y el símbolo, y pulsa **Ejecutar backtest**.

Los resultados incluyen: win rate, retorno total, Sharpe ratio, max drawdown, profit factor y la curva de equity completa.

---

## API REST

Base URL: `/api/v1`

| Recurso | Endpoints |
|---|---|
| Auth | `POST /auth/register` · `POST /auth/login` |
| Conectores | `GET/POST /connectors` · `POST /{id}/connect` · `POST /{id}/disconnect` · `GET /{id}/balance` |
| Estrategias | `POST /strategies/upload` · `GET /strategies` · `DELETE /strategies/{id}` |
| Bots | `GET/POST /bots` · `GET/DELETE /bots/{id}` · `POST /{id}/start\|pause\|resume\|stop` · `GET /{id}/trades` |
| Backtesting | `POST /backtesting/run` · `GET /backtesting/runs` · `GET /backtesting/runs/{id}` · `GET /backtesting/runs/compare` |
| Observabilidad | `GET /observability/trades` · `GET /observability/price` · `GET /observability/updown[/summary\|/current\|/live\|/live/history]` · `GET/POST /observability/predictions` · `DELETE /observability/predictions/{id}` |

Todos los endpoints (excepto `/auth/*` y `/health`) requieren `Authorization: Bearer <token>`.

---

## Tests

```bash
python -m pytest backend/tests/ -v
```

176 tests — conectores, rate limiter, strategy engine, bot executor, safety guard, backtesting,
JWT, auth, Polymarket, precio en vivo, rondas UP/DOWN y predicciones. Los 22 de
`test_bots_integration.py` necesitan la base de datos levantada (`docker compose up -d db`).

---

## Lanzador de escritorio

`panel.py` es una ventana PySide6 con botones Iniciar / Apagar que ejecutan `launch.sh`
(levanta la BD, el backend y el frontend, y abre el navegador) y `stop.sh`. Para
añadirlo al menú: crear un `.desktop` con `Exec=python /ruta/a/DataAxis/panel.py`.

---

## Migraciones

```bash
# Aplicar todas las migraciones
python -m alembic upgrade head

# Crear una nueva migración
python -m alembic revision --autogenerate -m "descripcion"

# Revertir la última
python -m alembic downgrade -1

# Ver estado actual
python -m alembic current
```

> `--autogenerate` requiere que la base de datos esté corriendo.

---

## Escribir una estrategia

Crea un archivo `.py` con una función `get_signal` (un símbolo a la vez) o `get_signals` (lista de señales para agregación).

```python
# Ejemplo: EMA Cross con score
import aiohttp
from dataclasses import dataclass

SYMBOL   = "BTCUSDT"
INTERVAL = "15m"

@dataclass
class Signal:
    strategy: str; direction: str; score: float; reason: str
    price: float = 0.0

def _ema(values: list[float], period: int) -> list[float]:
    k = 2 / (period + 1); r = [values[0]]
    for v in values[1:]: r.append(v * k + r[-1] * (1 - k))
    return r

async def get_signal(session: aiohttp.ClientSession) -> Signal | None:
    async with session.get(
        "https://fapi.binance.com/fapi/v1/klines",
        params={"symbol": SYMBOL, "interval": INTERVAL, "limit": 50},
    ) as resp:
        klines = await resp.json()

    closes = [float(k[4]) for k in klines]
    fast, slow = _ema(closes, 9), _ema(closes, 21)

    if fast[-2] < slow[-2] and fast[-1] > slow[-1]:
        return Signal("ema_cross", "LONG",  80.0, "EMA9 cruzó ↑ EMA21", closes[-1])
    if fast[-2] > slow[-2] and fast[-1] < slow[-1]:
        return Signal("ema_cross", "SHORT", 80.0, "EMA9 cruzó ↓ EMA21", closes[-1])
    return Signal("ema_cross", "NONE", 0.0, "Sin cruce", closes[-1])
```

Restricciones del sandbox:
- No se permiten: `import os`, `import subprocess`, `open()`, `eval()`, `exec()`, acceso a red que no sea `aiohttp`.
- Tiempo límite de ejecución: 10 segundos (configurable en `.env`).

---

## Licencia

[MIT](LICENSE)
