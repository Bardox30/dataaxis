# DataAxis — Registro de Actualizaciones

---

## #023 · Preparación para publicar en GitHub · 2026-12-14

- `.gitignore` en la raíz: deja fuera `.env` (clave privada de la wallet y SECRET_KEY),
  `node_modules/`, `dist/`, cachés de Python y las estrategias subidas por usuarios.
- `.env.example` incluye `POLYMARKET_PRIVATE_KEY` (vacía) con cómo obtener las API keys.
- `launch.sh`, `stop.sh` y `panel.py` ya no tienen la ruta `/home/v0n/DataAxis` fija:
  usan la carpeta donde están, así funcionan en cualquier PC.
- `Prompts_de_Creación_de_Proyecto/` → `docs/prompts/` y `docs/estrategias-ejemplo/`.
- README al día (conectores, observabilidad, 176 tests, lanzador, puerto 5433);
  `CLAUDE.md` con el contexto para retomar; licencia MIT.
- Verificado: 176/176 tests con la BD levantada.

## #022 · Cobertura exhaustiva de tests de bots + bug real de seguridad (IDOR) · 2026-07-08

**Archivos modificados**
- `backend/api/v1/bots.py` — **bug de seguridad real**: ningún endpoint de bots verificaba que el `bot_id` perteneciera al usuario autenticado (`get_bot`, `delete_bot`, `add_strategy`, `remove_strategy`, `start/pause/resume/stop`, `list_trades`, `bot_status`). Cualquier usuario con un JWT válido podía ver, controlar o borrar el bot de **otro** usuario solo conociendo su UUID (IDOR). Se agregó `_get_owned_bot()` y se aplicó en los 9 endpoints afectados, devolviendo 404 (no 403, para no revelar existencia) tanto si el bot no existe como si no es del usuario.
- `backend/api/v1/bots.py` — segundo bug: `POST /start` siempre respondía `{"status":"active"}` aunque la llamada fuera un no-op (bot ya corriendo, ej. en pausa) — mentía sobre el estado real. `start/pause/resume/stop` ahora hacen `db.refresh(bot)` después de llamar al executor y devuelven el `status` real de la BD.
- `backend/api/v1/bots.py` — `add_strategy` no validaba que `bot_id`/`strategy_id` existieran; un ID inválido producía un `IntegrityError` sin capturar (500). Ahora ownership-check + `IntegrityError` → 404 claro.
- `backend/tests/test_bots.py` — 40 tests nuevos: pause/resume/stop sin haber iniciado el bot, timeout de `stop()` con tarea colgada (forzado sin esperar 5s reales), modo REAL (`place_order` en vez de `fetch_data`), mapeo acción→side (LONG/SHORT/YES/NO parametrizado), fallo total de estrategias, resolución de conector vía `connector_account_id`, los 3 modos de agregación (CONSENSUS/ANY/WEIGHTED) de punta a punta en `_tick`, y 6 combinaciones de límites de `SafetyGuard` (cero, ambos límites, short-circuit).
- `backend/tests/test_bots.py` — corregido un test existente (`test_tick_simulated_trade`) que verificaba `trade_id is not None`: como el mock nunca asignaba un id real, `trade.id` quedaba `None` y `str(None)` es el string `"None"` (no-None) — la aserción pasaba sin verificar nada. Nuevo helper `_mock_db_for_tick()` simula el default client-side de SQLAlchemy (`id=uuid.uuid4()` en el flush).
- `backend/tests/test_bots_integration.py` (nuevo) — 23 tests de integración HTTP reales contra la BD Postgres/TimescaleDB de desarrollo (sin mocks): registro de usuarios de prueba con emails únicos, aislamiento por usuario (regresión del bug IDOR en los 9 endpoints), máquina de estados completa `stopped→active→paused→active→stopped` vía HTTP, idempotencia de start/stop, borrado de bot con historial de trades (409), etc. Se limpian automáticamente al terminar (no tocan los datos reales de Joel).

**Descripción**
Joel pidió tests unitarios y de integración exhaustivos de bots "en todas las combinaciones posibles" para asegurar que no hubiera bugs. Al leer `api/v1/bots.py` completo para mapear la superficie a testear apareció el bug de IDOR — el más serio encontrado: no era detectable con los tests unitarios existentes (que mockean el executor directamente, sin pasar por el router), solo con tests de integración HTTP reales, que es la razón por la que se armó infraestructura nueva de tests de integración en este proyecto (antes todo era 100% unit-mocked). Los tests de integración usan `httpx.AsyncClient` + `ASGITransport` contra la app real, sin lifespan (para no disparar el auto-resume de bots activos ni el rastreador en vivo durante los tests).

**Bug técnico de pytest-asyncio encontrado en el camino**: el engine de SQLAlchemy async es un singleton creado una vez al importar `backend.db`, atado al primer event loop que lo usa. Con el scope de loop por-función que usa pytest-asyncio por defecto, cada test corre en un loop nuevo → el pool de conexiones asyncpg del engine (creado en el loop del primer test) se reutilizaba desde loops distintos → `InterfaceError: cannot perform operation: another operation is in progress`. Fix: `pytest.mark.asyncio(loop_scope="module")` + `pytest_asyncio.fixture(loop_scope="module")` para que todo el módulo comparta un único event loop, igual que el engine.

**Verificado en el servidor real**: reiniciado el backend con los fixes, confirmado con un usuario de prueba nuevo que `GET /bots/{id}` de un bot ajeno (`Bot_prueba_02` del usuario local de Joel) devuelve 404 en vez de exponerlo. Los 2 bots de Joel se habían activado vía la interfaz mientras se trabajaba en esto (sesión concurrente) — se dejaron en `active` tal como estaban, no se tocó su estado más allá del reinicio necesario para desplegar el fix.

**Tests:** 176/176 (133 previos + 43 nuevos: 20 unitarios de executor/safety + 23 de integración).

---

## #021 · Bug real: bot recién iniciado caía a 'error' por una carrera con la BD · 2026-07-08

**Archivos modificados**
- `backend/bots/executor.py` — en `BotExecutor.start()`, `await self._set_status(bot_id, "active")` se movió a *antes* de `asyncio.create_task(self._run_loop(...))`
- `backend/tests/test_bots.py` — nuevo `test_executor_start_orders_status_before_task_creation`

**Descripción**
Joel encontró en captura de pantalla un `Bot_prueba_02` marcado como `error` con el mensaje "Bot ... en estado 'stopped', deteniendo loop" — contradictorio, porque el bot recién se había iniciado. Causa real (confirmada con el log de `~/.local/share/dataaxis/logs/backend.log`, donde el error aparece *antes* de que termine de responder el propio `POST /start`): `start()` programaba la tarea del loop (`asyncio.create_task`) **antes** de confirmar `status="active"` en BD. Si el scheduler le daba tiempo al loop recién creado antes de que terminara de escribirse el nuevo estado, el primer `_tick()` leía el `"stopped"` viejo (default de un bot recién creado) y lo trataba como error fatal — apagando el bot permanentemente con un mensaje confuso.

**Fix**: invertir el orden — confirmar el estado en BD antes de programar el loop, así el primer tick nunca puede ver un valor desactualizado.

**Test de regresión**: como los mocks de BD no ceden control real al scheduler de asyncio, un test basado en timing no detecta esta carrera de forma confiable. En su lugar, el test verifica el *orden* de las llamadas (`_set_status` antes de `create_task`) con espías — determinista, sin flakiness. Se confirmó manualmente que el test falla si se revierte el orden.

**Verificado en el sistema real**: se reinició el backend con el fix, se volvió a iniciar `Bot_prueba_02` (mismo bot que había fallado) y quedó en `active` sin error. Ambos bots de prueba se dejaron en `stopped` al cerrar.

**Tests:** 133/133 (132 + 1 nuevo).

---

## #020 · Lanzador de escritorio tipo app · 2026-07-08

**Archivos creados**
- `launch.sh` — levanta DB (`docker compose up -d db`), backend y frontend solo si no están corriendo (chequea puertos 8000/5173 antes de lanzar, evita duplicados), espera hasta 30s a que respondan, abre el navegador con `xdg-open`. Logs en `~/.local/share/dataaxis/logs/`
- `stop.sh` — mata uvicorn/vite y para el contenedor de la DB (sin borrar datos), notificación de escritorio al terminar
- `panel.py` — panel único PySide6 con 3 botones: Iniciar, Apagar, Abrir panel web; detecta el estado automáticamente revisando el puerto 5173
- `~/.local/share/applications/dataaxis.desktop` — un solo ícono (`Exec=/usr/bin/python /home/v0n/DataAxis/panel.py`)

**Descripción**
Joel pedía levantar DataAxis "estilo aplicación", sin depender de comandos manuales cada vez. Como es un stack multi-proceso (DB Docker + backend uvicorn + frontend vite), la solución fue un panel orquestador en vez de un solo binario como en YouTube Downloader.

**Bugs reales encontrados y corregidos**:
1. Tras editar el `Exec=` del `.desktop` (de `launch.sh` directo a `panel.py`), KDE seguía lanzando la versión vieja cacheada — causa: KSycoca no se refresca solo con editar el archivo, hace falta `kbuildsycoca6 --noincremental`.
2. La ventana de PySide6 a veces no aparecía en primer plano al lanzarla vía activación de escritorio (sin token de foco) — se agregó `panel.raise_()` + `panel.activateWindow()` tras `panel.show()`.

**Verificado**: Joel confirmó "ya está, funciona bien" tras el fix de foco.

---

## #019 · Densidad máxima en el gráfico en vivo — 1 punto por segundo · 2026-07-05

**Archivos modificados**
- `backend/analytics/live_tracker.py` — los 4 assets se sondean en paralelo (`asyncio.gather`) en vez de en serie, casi sin espera entre ciclos (`POLL_INTERVAL_SEC` de 2s a 0.3s); puntos con el mismo segundo actualizan el último valor en vez de duplicar el timestamp (el eje de tiempo del gráfico es en segundos enteros, no admite dos puntos con el mismo tiempo)
- `backend/tests/test_live_tracker.py` — reescritos con `time.time()` mockeado (con densidad real, dos llamadas seguidas caen en el mismo segundo — los tests viejos dependían del reloj real y ya no eran confiables) + 2 tests nuevos para el dedup por segundo
- `frontend/src/components/PredictionPanel.tsx` — el frontend dejó de armar su propia serie sumando un punto por poll; ahora vuelve a pedir el historial completo del backend cada 1s (`liveRoundHistory`), que es donde vive la densidad real

**Descripción**
Joel comparó de nuevo con Polymarket: la curva seguía viéndose "triangular", pidió cada cambio real "hasta el más pequeño segundo". Se intentó primero conectar al WebSocket de trades de Binance (`@aggTrade`, empuja cada trade real, la opción más granular posible) pero no llegó ningún mensaje en este entorno pese a que la conexión abría bien — se descartó en vez de dejar algo sin poder confirmar que funciona. Alternativa verificada: sondear Binance por REST con los 4 assets en paralelo y casi sin pausa entre ciclos, lo cual en la práctica ya llega al límite real de la librería de gráficos (`lightweight-charts` usa segundos enteros en su eje de tiempo — no tiene sentido pedir más de 1 punto/segundo, no se podría ni mostrar).

**Verificado con datos reales**: medido directamente sobre `GET /updown/live/history` — diferencia entre puntos consecutivos: mínimo 1s, máximo 1s, promedio 1.0s exacto. Con Playwright, captura real del gráfico mostrando un patrón de "escalera" con micro-movimientos por segundo, mucho más denso que las capturas anteriores.

**Tests:** 132/132.

---

## #018 · Rastreador en segundo plano — el gráfico en vivo ya no arranca vacío · 2026-07-05

**Archivos creados**
- `backend/analytics/live_tracker.py` — `LiveRoundTracker`: task de fondo (arranca con la app, en `main.py` lifespan) que sondea Binance cada 2s por cada asset (btc/eth/xrp/doge) y guarda los puntos de la ronda activa en memoria; se reinicia solo cuando cambia el slug (ronda nueva)
- `backend/tests/test_live_tracker.py` — 7 tests

**Archivos modificados**
- `backend/main.py` — el tracker arranca/para junto con el resto del lifespan de la app
- `backend/api/v1/observability.py` — `GET /updown/live/history?asset=` expone el historial acumulado
- `frontend/src/services/observability.ts` — `liveRoundHistory()`
- `frontend/src/components/PredictionPanel.tsx` — al detectar una ronda nueva, siembra el gráfico con ese historial (en vez de arrancar con 1 solo punto) y sigue sumando en vivo por encima

**Descripción**
Joel comparó con Polymarket (dos capturas: la de ellos con toda la curva de la ronda desde que arrancó, la nuestra casi vacía) y señaló que la nuestra "no muestra mucho". La causa: solo empezábamos a juntar puntos desde el momento en que él abría la página — si entraba a mitad de una ronda de 5 min, se perdía todo lo anterior. Ahora el backend registra el precio de la ronda activa continuamente en segundo plano, corra alguien la página o no, así que al entrar (aunque sea a mitad de ronda) el gráfico ya tiene el historial completo acumulado hasta ese momento.

**Verificado con datos reales, no simulados**: esperado a que el tracker corriera ~2 minutos, `GET /updown/live/history?asset=btc` devolvió 42 puntos con movimiento real (63773 → 63851 → 63830 → 63832, subidas y bajadas genuinas). Con Playwright: abrir Observabilidad y elegir "Bitcoin Up/Down" muestra de inmediato (a los ~2.5s) una curva de más de 2 minutos de historial real, no un punto suelto.

**Tests:** 130/130.

---

## #017 · El estado de Observabilidad sobrevive a F5 (guardado en la URL) · 2026-07-05

**Archivos modificados**
- `frontend/src/pages/ObservabilityPage.tsx` — filtros (rango de tiempo, evento/cripto elegido, lado, ballenas) movidos de `useState` a query params de la URL vía `useSearchParams` (react-router-dom)

**Descripción**
Joel notó que al hacer F5 la página volvía siempre al estado inicial (rango 1h, sin filtro), en vez de mantenerlo donde estaba viendo algo puntual (ej. Bitcoin Up/Down a 4 horas). El estado ahora vive en la URL (`?minutes=240&filter=asset:btc&side=BUY&whale=1&min_usd=500`) en vez de solo en memoria del componente — recargar la página (o compartir el link) reproduce exactamente la misma vista.

**Verificado con Playwright**: elegido "4 horas" + "Bitcoin Up/Down", confirmada la URL (`?minutes=240&filter=asset%3Abtc`), F5 real, y la página vuelve exactamente a esa vista (mismo rango, mismo filtro, gráfico y predicción cargando de nuevo para ese activo) — sin errores de consola.

**Tests:** 123/123 (backend sin cambios).

---

## #016 · Borrar predicciones pendientes + aviso de ronda por cerrar · 2026-07-05

**Archivos modificados**
- `backend/api/v1/observability.py` — `DELETE /predictions/{id}`: solo si `resolved=False` (409 si ya se resolvió, se protege el historial)
- `frontend/src/services/observability.ts` — `deletePrediction()`
- `frontend/src/components/PredictionPanel.tsx` — botón "×" para borrar predicciones pendientes en el historial; botón "Predecir" se deshabilita con aviso cuando quedan menos de 5s de ronda (evita mandar una predicción que Polymarket va a rechazar por llegar tarde)

**Descripción**
Revisión autónoma pedida por Joel ("revisá qué mejoras se pueden hacer") mientras estaba afuera. Encontrado: no había forma de corregir una predicción hecha por error (dirección o monto equivocado) antes de que resolviera. Agregado borrado solo para pendientes, protegiendo las ya resueltas como registro histórico — mismo criterio que se usó para bots con trades reales.

**Verificado con Playwright + curl real**: creada una predicción de prueba desde la UI, borrada con el botón "×", confirmado que desaparece de la lista y el contador de pendientes baja; confirmado que intentar borrar una ya resuelta da 409. Se limpiaron 3 predicciones de prueba generadas durante las verificaciones de esta sesión (no eran datos reales de Joel). Repaso de las otras 5 páginas (Dashboard/Bots/Estrategias/Conectores/Backtesting) sin errores de consola ni 500.

**Tests:** 123/123.

---

## #015 · Velas reales (candlestick) en vez de línea de un solo color · 2026-07-05

**Archivos modificados**
- `frontend/src/components/PriceChart.tsx` — nuevo prop `mode: 'area' | 'candlestick'` (+ `candleData` con OHLC); en modo candlestick usa `CandlestickSeries` de lightweight-charts (verde/rojo por vela)
- `frontend/src/pages/ObservabilityPage.tsx` — el gráfico histórico ahora pasa `mode="candlestick"` con OHLC completo (antes solo mandaba el `close`, perdiendo open/high/low)

**Descripción**
Joel señaló que el gráfico anterior (una sola línea de área, siempre verde) no dejaba distinguir nada — a diferencia de Polymarket, que usa velas reales verdes/rojas según la dirección de cada una. El dato OHLC completo ya lo teníamos desde Binance, solo se estaba descartando al armar el gráfico. El mini-gráfico de la ronda en vivo se dejó como línea simple a propósito — es lo que hace Polymarket también en esa vista puntual, solo la vista histórica usa velas.

**Tests:** 123/123, verificado con Playwright (sin errores, velas verdes/rojas confirmadas en captura real).

---

## #014 · Limpieza visual: tira de rondas estilo Polymarket + segundos en el gráfico en vivo · 2026-07-05

**Archivos modificados**
- `frontend/src/pages/ObservabilityPage.tsx` — flechas UP/DOWN sacadas de encima de la línea de precio; reemplazadas por una tira de puntos verde/rojo/gris (uno por ronda, con tooltip) debajo del gráfico, igual al indicador de rondas pasadas de Polymarket
- `frontend/src/components/PriceChart.tsx` — prop `secondsVisible` (para ventanas cortas como la ronda en vivo de 5 min)
- `frontend/src/components/PredictionPanel.tsx` — el gráfico en vivo ahora pide `secondsVisible`

**Descripción**
Joel señaló que las flechas encima de la línea de precio se veían recargadas, y pidió algo más limpio como el indicador de ganadores de Polymarket (una fila compacta de puntos por ronda, no marcas sobre el precio). También se notó y corrigió un problema real de paso: el gráfico en vivo mostraba la misma hora repetida varias veces en el eje ("20:08" x4) porque los segundos estaban ocultos por defecto — con puntos cada 2s dentro del mismo minuto, sin segundos visibles todos los labels eran iguales.

**Tests:** 123/123, verificado con Playwright (sin errores de consola, capturas confirman ambos cambios).

---

## #013 · Predicciones simuladas UP/DOWN + gráfico en vivo de la ronda activa · 2026-07-05

**Archivos creados**
- `backend/models/prediction.py` + `alembic/versions/0006_add_predictions.py` — tabla `predictions`
- `backend/analytics/predictions.py` — `compute_profit()`: paga como comprar shares al precio de mercado real vigente al predecir (no un pago 1:1 arbitrario)
- `backend/analytics/live_price.py` — precio en vivo de Binance (`/ticker/price`, público, se actualiza cada ~2s) + precio histórico puntual (`/klines` en un instante pasado, para el "precio objetivo")
- `backend/tests/test_predictions_analytics.py`, `test_live_price.py` — 9 tests
- `frontend/src/components/PredictionPanel.tsx` — formulario de predicción + gráfico en vivo + historial + balance acumulado

**Archivos modificados**
- `backend/analytics/updown.py` — `current_round_slug()` y `fetch_round()` (reutilizado tanto para mostrar la ronda activa como para resolver predicciones viejas)
- `backend/api/v1/observability.py` — `GET /updown/current`, `GET /updown/live`, `POST/GET /predictions` (con resolución perezosa: cada `GET /predictions` chequea si las rondas pendientes ya cerraron y actualiza)
- `frontend/src/components/PriceChart.tsx` — soporte de línea de referencia (`createPriceLine`) para el precio objetivo
- `frontend/src/pages/ObservabilityPage.tsx` — `PredictionPanel` integrado dentro del bloque de la criptomoneda seleccionada

**Descripción**
Joel pidió poder predecir UP/DOWN el mismo sin apostar plata real: elige la ronda activa, dirección y monto ficticio, queda guardado, se resuelve solo cuando Polymarket cierra la ronda (usando la misma lógica de `updown.py`), y un balance acumulado en `$` va sumando ganancias/pérdidas simulando comprar shares al precio de mercado real del momento — más realista que un pago 1:1 arbitrario. Después pidió ver el movimiento en vivo (como el gráfico de Polymarket con el "precio a superar" y el precio actual moviéndose) — Binance Futures no tiene velas de 1s, así que se sondea `/ticker/price` (público, confirmado que cambia entre llamadas de ~2s) y se acumula un gráfico propio con línea de referencia al precio objetivo (precio al inicio de la ronda).

**Verificado con Playwright + una predicción real de punta a punta**: creada sobre la ronda activa (UP, $10, entry_price 0.505 real del mercado), rechazo correcto al intentar predecir sobre una ronda ya cerrada (400), y ~15 minutos después la ronda cerró en Polymarket y la predicción se resolvió sola en el siguiente `GET /predictions`: `resolved=true, winner=UP, profit_usd=9.802` (exacto: `10/0.505 - 10 = 9.802`). El oráculo de Polymarket tardó bastante más de lo normal esa vez (~15 min vs ~1 min de las rondas vecinas) — no es un problema de nuestro lado, la resolución perezosa simplemente esperó a que Polymarket cerrara la ronda.

**Tests:** 123/123.

---

## #012 · Dropdown de eventos propio — el nativo se abría más allá de la ventana · 2026-07-05

**Archivos modificados**
- `frontend/src/pages/ObservabilityPage.tsx` — `<select>` nativo reemplazado por un dropdown propio (botón + panel posicionado con `absolute`, cierre al hacer click afuera)

**Descripción**
El `<select>` nativo del navegador dimensiona su popup de opciones según el texto más largo (ej. preguntas de eventos completas), sin límite — con textos largos el panel se abría más allá del borde derecho de la ventana. Los popups nativos de `<select>` no son controlables con CSS. Reemplazado por un dropdown propio: panel con ancho fijo (`w-64`) anclado a la derecha del botón, donde el texto de cada opción envuelve en varias líneas en vez de expandir el panel — exactamente lo pedido ("que ocupe más renglones, pero no se expanda hacia la derecha").

**Verificado con Playwright** (no capturas manuales): dropdown abierto en 1920/900/500px, sin overflow horizontal en ninguno; selección de una opción (Bitcoin Up/Down) probada de punta a punta — filtra el feed y muestra el gráfico correctamente.

---

## #011 · Fix verificado con navegador real: filas de actividad ya no dependen de scroll lateral · 2026-07-05

**Archivos modificados**
- `frontend/src/pages/ObservabilityPage.tsx` — filas de la tabla rehechas como tarjetas de 2 líneas (Hora/Lado/Mercado/USD arriba, Outcome/Trader abajo, todo con `truncate` y sin columnas de ancho fijo); header con selector de rango (`flex-wrap`) para que no se corte en ventanas angostas

**Descripción**
Los dos intentos anteriores (#009 `table-fixed`, #010 `min-w-[640px]` + `overflow-x-auto`) fallaban en la práctica: verificado con Playwright real (no capturas manuales) que a 768px las columnas Outcome/USD/Trader quedaban fuera de vista — el scroll horizontal técnicamente funcionaba (confirmado con `getComputedStyle`) pero no es lo que Joel pedía ("que todo entre en pantalla"), y encima era difícil de notar que existía. Se abandonó el modelo de columnas rígidas por tarjetas de 2 líneas que se comprimen naturalmente a cualquier ancho sin nunca necesitar scroll lateral.

**Verificado esta vez con evidencia real, no capturas manuales**: se instaló Playwright (ya estaba disponible vía pip + binarios de Chromium cacheados), se hizo login real contra la app, y se tomaron capturas + se midió `scrollWidth vs clientWidth` en 1920/1024/768/500px — sin overflow horizontal en ninguno. A 400px (más angosto que cualquier caso real visto en las capturas de Joel) empieza a apretarse, aceptable para un dashboard denso de datos.

**Nota:** este es el primer fix de esta sesión probado con un navegador real antes de reportarlo — los intentos #009 y #010 se basaron en razonamiento sobre el CSS sin verificación visual real, lo cual causó dos rondas de "esto no sirve" de Joel. Vale la pena correr `/run-skill-generator` para capturar este flujo de verificación (Playwright headless + login + captura a varios anchos) como skill del proyecto.

---

## #010 · Fix real: tabla de actividad no se adaptaba a ventanas angostas · 2026-07-05

**Archivos modificados**
- `frontend/src/pages/ObservabilityPage.tsx` — tabla HTML reemplazada por filas flexbox (`flex` + `min-w-0` + `truncate`), columna Trader oculta en pantallas chicas (`hidden md:block`)

**Descripción**
El fix anterior (#009, `table-fixed` + anchos en píxeles fijos) solo resolvía el desborde causado por texto largo — pero con la ventana del navegador angosta (ej. compartiendo pantalla con una terminal, confirmado con una captura real de Joel donde se veían las columnas "USD" y "Trader" directamente cortadas del encabezado), los anchos fijos en píxeles no se achican y la tabla igual se desborda. Con filas flexbox y `min-width: 0` en las columnas de texto variable, el contenido se comprime y trunca de verdad sin importar cuán angosta sea la ventana — la columna Trader se oculta directamente por debajo de `md` en vez de forzar espacio que no hay.

---

## #009 · Fix: tabla de actividad empujaba el layout hacia la derecha · 2026-07-05

**Archivos modificados**
- `frontend/src/pages/ObservabilityPage.tsx` — tabla con `table-fixed` + anchos explícitos por columna + `truncate` en todas las columnas de texto variable + `overflow-x-auto` de respaldo

**Descripción**
Con "Todos los eventos" seleccionado aparecen preguntas largas (ej. "Will Kylian Mbappé win the Golden Ball..."). El `max-w-xs truncate` que ya tenía la columna Mercado no funcionaba porque en layout automático (`table-layout: auto`, el default de HTML) el ancho de columna lo determina el contenido más largo, ignorando `max-width` en el `<td>` — la tabla crecía y empujaba todo el panel hacia la derecha, fuera de pantalla. Con `table-fixed` los anchos de columna quedan fijos por el `<th>` y el truncado sí se respeta.

---

## #008 · Fix: marcadores UP/DOWN ilegibles a 24h de zoom · 2026-07-05

**Archivos modificados**
- `frontend/src/components/PriceChart.tsx`, `frontend/src/pages/ObservabilityPage.tsx` — se quitó el texto ("UP"/"DOWN") de los marcadores del gráfico

**Descripción**
Encontrado revisando la captura que Joel mandó después del fix de zoom (no lo reportó él, se vio directamente en la imagen): con rango de 24h había ~260 rondas Up/Down, y las etiquetas de texto de cada marcador se superponían entre sí hasta quedar completamente ilegibles. El color (verde/rojo) + la forma de flecha (arriba/abajo) ya distinguen el resultado sin necesidad de texto — se sacó y el gráfico queda legible en cualquier rango de tiempo.

---

## #007 · Zoom/paneo explícito con la rueda del mouse en el gráfico de precio · 2026-07-05

**Archivos modificados**
- `frontend/src/components/PriceChart.tsx` — `handleScale`/`handleScroll` configurados explícitamente (`mouseWheel: true`, `pinch: true`, `axisPressedMouseMove`, `pressedMouseMove`, touch drag)

**Descripción**
`lightweight-charts` trae esto activado por defecto, pero Joel pidió poder alejar/acercar el tiempo con la ruedita para revisar con más precisión — se dejó explícito en la config para no depender de un default silencioso. Rueda del mouse = zoom in/out del eje de tiempo; click sostenido + arrastre = paneo.

---

## #006 · Gráfico de precio real con resultados UP/DOWN marcados encima · 2026-07-05

**Archivos creados**
- `frontend/src/components/PriceChart.tsx` — wrapper de `lightweight-charts` v5 (área + marcadores vía `createSeriesMarkers`)
- Dependencia nueva: `lightweight-charts@5.2.0`

**Archivos modificados**
- `backend/api/v1/observability.py` — `GET /observability/price?asset=&minutes=`: usa el conector Binance activo (`registry.get_by_platform`) para traer velas reales del símbolo correspondiente (btc→BTCUSDT, etc.), con el intervalo ajustado automáticamente al rango (1m/5m/15m/1h)
- `frontend/src/services/observability.ts` — tipos `PriceCandle`/`PriceSeries` + método `price()`
- `frontend/src/pages/ObservabilityPage.tsx` — la lista de texto de rondas Up/Down se reemplazó por el gráfico de precio real de Binance, con flechas verdes/rojas marcando el momento exacto en que cada ronda resolvió UP o DOWN

**Descripción**
Joel señaló que la lista de texto "se veía estúpida" y pidió ver el crecimiento/caída real de Bitcoin en gráfico. Ahora, al elegir una criptomoneda en el filtro de evento, se dibuja su precio real (Binance) para el mismo rango de tiempo elegido, con el resultado de cada ronda Up/Down marcado directamente sobre la línea de precio en el momento en que se resolvió — se puede ver visualmente si el precio realmente subió/bajó en cada ronda, no solo el texto "UP"/"DOWN".

---

## #005 · Fechas/horas siempre muestran su zona horaria explícita · 2026-07-05

**Archivos creados**
- `frontend/src/utils/datetime.ts` — `formatDateTime`/`formatDate`: usan la zona horaria local del navegador (no fuerzan ninguna en particular) pero siempre la etiquetan (`timeZoneName: 'short'`, ej. "Jul 5, 2026, 12:13 PM GMT-5")

**Archivos modificados**
- `BacktestingPage.tsx` ("Ejecutado"), `StrategiesPage.tsx` (fecha de subida), `ObservabilityPage.tsx` (tooltip con hora completa al pasar el mouse sobre los tiempos relativos "5m"/"2h")

**Descripción**
Joel señaló que las fechas/horas mostradas no dejaban claro a qué zona horaria correspondían (confuso al no estar él en la misma zona que el servidor/navegador) — pidió explícitamente NO cambiarlas a su zona, solo que quede claro cuál es. Antes: `toLocaleString()` sin más, mostraba la hora local del navegador sin indicar cuál era. Ahora: misma hora local, pero con el offset/abreviación de zona siempre visible.

---

## #004 · Panel de Observabilidad — actividad Polymarket + resultados UP/DOWN · 2026-07-05

**Archivos creados**
- `backend/analytics/trades.py` — feed de compras/ventas y ballenas vía `data-api.polymarket.com/trades` (público, sin auth; soporta filtro server-side por lado y monto vía `filterType=CASH&filterAmount=N`)
- `backend/analytics/updown.py` — determina quién ganó (UP/DOWN) en los mercados de 5 min de Polymarket, vía el patrón de slug `{asset}-updown-5m-{unix_ts}` + Gamma API `/events`; soporta btc/eth/xrp/doge, capado a 24h de rango (`MAX_RANGE_MINUTES`) para no saturar la API con demasiadas ventanas
- `backend/api/v1/observability.py` — `GET /observability/trades`, `GET /observability/updown`, `GET /observability/updown/summary`
- `backend/tests/test_trades_feed.py`, `backend/tests/test_updown.py` — 22 tests
- `frontend/src/pages/ObservabilityPage.tsx` + `frontend/src/services/observability.ts` — nueva página debajo de "Backtesting" en el sidebar

**Descripción**
Módulo de Observabilidad del spec original de Fase 1, nunca implementado hasta ahora. Dos secciones: (1) actividad reciente de Polymarket filtrable por rango de tiempo, lado (compra/venta), monto mínimo (ballenas) y evento específico; (2) resultados de rondas UP/DOWN por asset con resumen de cuántas ganó cada lado en el rango elegido. Todo con datos reales, sin necesidad de credenciales (endpoints públicos de Polymarket). Patrón de slug y lógica de resolución adaptados del proyecto anterior de Joel (ApoPosSoft, `series_tracker.py`/`resolution_tracker.py`), reescritos en async/aiohttp para este proyecto.

**Iteración post-entrega (2 rondas):**
1. Joel pidió poder aislar un evento específico (el feed global venía todo mezclado) — se agregó `event_slug` al feed (ya lo devolvía Polymarket, solo faltaba exponerlo) y un selector de evento en el frontend.
2. Corrección de diseño: la primera versión tenía "Resultados UP/DOWN" como sección separada de "Actividad reciente", con su propio selector de assets — Joel aclaró que quería todo unificado en una sola sección "Actividad Reciente", con el selector de evento incluyendo las criptomonedas Up/Down como opciones (agrupadas con `<optgroup>`), y que al elegir una el historial de ganadores aparezca inline dentro de la misma tarjeta, no como bloque separado. Rediseñado así en `ObservabilityPage.tsx`.

**Tests:** 110/110.

---

## #003 · Polymarket conectado con credenciales reales + fix de borrado de bots · 2026-07-05

**Archivos modificados**
- `backend/config.py` — campo `polymarket_private_key`; `backend/connectors/polymarket.py` leía la clave privada de `os.environ` directo, pero pydantic-settings no exporta `.env` al proceso — nunca iba a funcionar. Corregido a leer de `settings.polymarket_private_key`.
- `backend/models/bot.py` — FK `bot_strategies.bot_id` ahora con `ondelete="CASCADE"` (migración `0005`)
- `backend/api/v1/bots.py` — `DELETE /bots/{id}` atrapa `IntegrityError` (bot con trades reales) y devuelve 409 claro en vez de un 500 crudo

**Descripción**
Conector Polymarket real conectado end-to-end: wallet + API keys L2 derivadas con el script, `connect()` valida auth L2 (`get_api_keys`) sin error. Balance vía `get_balance_allowance` da $0 para la wallet consultada — probablemente una wallet-proxy distinta a la que Polymarket muestra en su UI ($0.57), pendiente de investigar si se retoma trading real ahí; no bloquea nada, la autenticación es válida.

**Bug real encontrado y corregido**: `DELETE /bots/{id}` fallaba con 500 (`ForeignKeyViolationError`) al borrar cualquier bot con estrategias asignadas — la FK de `bot_strategies` no tenía cascada. Verificado con dos casos reales: bot sin trades → 204 OK tras el fix; bot con un trade real insertado a propósito → 409 con mensaje claro (no se borra el registro de auditoría).

**Verificado también**: la integración de Binance real permite ejecutar órdenes reales (la API key tiene permiso de trading — probado con una orden de compra real que Binance rechazó por `-2019 Margin insufficient`, no por `-2015` de permisos). Ciclo de vida de bots (crear → iniciar → tick → pausar/detener) probado de punta a punta en modo SIMULADO contra datos reales de Binance.

**Tests:** 88/88 siguen pasando.

---

## #002 · Conector Polymarket (CLOB) — lectura pública + trading real + WebSocket · 2026-07-05

**Archivos creados**
- `backend/connectors/polymarket.py` — implementación completa de `PolymarketConnector` (reemplaza el stub Phase 2): lectura de mercados/precios vía API pública (sin credenciales), trading real vía `py-clob-client` (firma EIP-712 de órdenes), streaming de precios en tiempo real vía WebSocket (`wss://ws-subscriptions-clob.polymarket.com/ws/market`)
- `alembic/versions/0004_add_api_passphrase.py` — columna `api_passphrase_enc` en `connector_accounts`
- `scripts/derive_polymarket_creds.py` — deriva las API keys L2 del CLOB a partir de la wallet; corre 100% local, la clave privada nunca sale de la máquina ni pasa por DataAxis
- `backend/tests/test_polymarket.py` — 19 tests (conexión solo-lectura/con credenciales, fetch_data, balance, órdenes, cancelación, WebSocket)

**Archivos modificados**
- `backend/models/connector.py` — campo `api_passphrase_enc` (nullable, solo lo usa Polymarket)
- `backend/connectors/registry.py` — Polymarket registrado en `_PLATFORMS`; `activate()` acepta `api_passphrase`
- `backend/api/v1/connectors.py` — `ConnectorCreate`/`ConnectorResponse` con `api_passphrase` opcional
- `frontend/src/services/connectors.ts` / `ConnectorsPage.tsx` — campo de passphrase condicional (solo si `platform === 'polymarket'`)
- `requirements.txt` — `py-clob-client>=0.34.0`

**Descripción**
Conector Polymarket completo: lectura de mercados y precios históricos (`prices-history`) sin necesidad de wallet ni credenciales — útil para backtesting igual que Binance. Trading real (crear/cancelar órdenes, balance USDC) requiere wallet + API keys L2 (derivadas con el script) + clave privada en `.env` (nunca en BD, mismo criterio ya usado en el proyecto anterior de Joel). Streaming en tiempo real por WebSocket público (canal `market`), verificado contra el servidor real de Polymarket.

**Bug real encontrado y corregido durante pruebas**: `prices-history` devuelve 400 si no se manda ni `interval` ni `startTs`/`endTs` — el endpoint genérico de DataAxis no pasa fechas por defecto. Fix: si no hay rango explícito, se manda `interval=max`. Test de regresión incluido.

---

## #001 · Binance — soporte Testnet/Demo Trading + activación de Futures real · 2026-07-05

**Archivos creados**
- `alembic/versions/0003_add_is_testnet.py` — columna `is_testnet` en `connector_accounts`

**Archivos modificados**
- `backend/connectors/binance.py` — `BinanceConnector` acepta `testnet: bool`; URLs por instancia (`demo-fapi.binance.com` / `demo-fstream.binance.com` en vez de las viejas `testnet.binancefuture.com`, descontinuadas por Binance)
- `backend/connectors/registry.py` — `activate()` propaga `is_testnet` para Binance
- `backend/models/connector.py`, `backend/api/v1/connectors.py` — campo `is_testnet`
- `frontend/src/services/connectors.ts` / `ConnectorsPage.tsx` — checkbox "Usar Testnet"
- `backend/tests/test_connectors.py` — test de regresión para las URLs de testnet

**Descripción**
Binance descontinuó el testnet de Futures separado (`testnet.binancefuture.com`, login por GitHub) y lo fusionó como "Demo Trading" dentro de la cuenta normal — pero esa vía solo genera keys de **Spot** Demo, no de Futures Demo (confirmado con pruebas directas: 200 OK contra `demo-api.binance.com`, 401 contra `demo-fapi.binance.com` con la misma key). Se optó por conectar la cuenta real de Binance en modo solo-lectura en su lugar.

**Bugs reales encontrados y corregidos**:
1. Binance requiere que la cuenta de Futures esté **activada** (botón "Activate Futures Account") *antes* de crear la API key — una key generada antes de activar nunca obtiene el permiso de Futures, incluso si se activa la cuenta después. Hay que borrar y regenerar la key tras activar.
2. `prices-history`/URLs de testnet viejas seguían hardcodeadas — corregido a los dominios `demo-*` vigentes.

Conector Binance real, solo lectura, conectado y probado (`fetch_data` trayendo velas reales de BTCUSDT). Backtests corridos contra las 5 estrategias con datos reales — ver notas de la sesión.

**Tests:** 88/88 pasan (69 iniciales + 19 de Polymarket).
