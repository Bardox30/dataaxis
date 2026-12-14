#!/bin/bash
# Apaga DataAxis: backend, frontend y la base de datos.
DATAAXIS_DIR="$(cd "$(dirname "$0")" && pwd)"
LOG_DIR="$HOME/.local/share/dataaxis/logs"
mkdir -p "$LOG_DIR"

notify() {
    command -v notify-send >/dev/null 2>&1 && notify-send -i office-chart-line "DataAxis" "$1"
}

pkill -f "uvicorn backend.main:app" 2>/dev/null
pkill -f "node.*frontend/node_modules/.bin/vite" 2>/dev/null

cd "$DATAAXIS_DIR" && docker compose stop db >> "$LOG_DIR/docker.log" 2>&1

notify "Apagado: backend, frontend y base de datos detenidos."
