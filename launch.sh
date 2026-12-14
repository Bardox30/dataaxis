#!/bin/bash
# Lanzador de DataAxis: levanta DB + backend + frontend (si no están corriendo) y abre el navegador.
set -e

DATAAXIS_DIR="$(cd "$(dirname "$0")" && pwd)"
LOG_DIR="$HOME/.local/share/dataaxis/logs"
mkdir -p "$LOG_DIR"

cd "$DATAAXIS_DIR"

port_open() {
    curl -s -o /dev/null --max-time 1 "http://localhost:$1"
}

notify() {
    command -v notify-send >/dev/null 2>&1 && notify-send -i office-chart-line "DataAxis" "$1"
}

# 1. Base de datos (TimescaleDB en Docker)
docker compose up -d db >> "$LOG_DIR/docker.log" 2>&1

# 2. Backend (solo si no hay nada en el puerto 8000)
if ! port_open 8000/docs; then
    nohup python -m uvicorn backend.main:app --port 8000 >> "$LOG_DIR/backend.log" 2>&1 &
    disown
fi

# 3. Frontend (solo si no hay nada en el puerto 5173)
if ! port_open 5173; then
    (cd "$DATAAXIS_DIR/frontend" && nohup npm run dev >> "$LOG_DIR/frontend.log" 2>&1 &)
fi

# 4. Esperar a que ambos respondan (hasta 30s) antes de abrir el navegador
for i in $(seq 1 30); do
    if port_open 8000/docs && port_open 5173; then
        break
    fi
    sleep 1
done

if port_open 8000/docs && port_open 5173; then
    xdg-open "http://localhost:5173" >/dev/null 2>&1 &
else
    notify "Error: backend o frontend no respondieron a tiempo. Revisa $LOG_DIR"
fi
