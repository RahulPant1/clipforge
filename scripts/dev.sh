#!/usr/bin/env bash
# Starts FastAPI (8000) + Vite (5173). Ctrl+C stops both.  Usage: bash scripts/dev.sh
# (To use ClipForge rather than develop it: scripts/start.sh / the desktop shortcut — one server, no Vite.)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "$ROOT/scripts/env.sh"

cd "$ROOT/backend"
# Graceful-shutdown timeout: video streams aborted by the browser can leave the Vite proxy holding a stalled
# connection open, and without a timeout --reload waits for it forever (API silently stops responding).
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --timeout-graceful-shutdown 3 &
API=$!
cd "$ROOT/frontend"
npm run dev &
UI=$!

trap 'kill $API $UI 2>/dev/null' INT TERM EXIT
echo "API → http://127.0.0.1:8000/docs    UI → http://127.0.0.1:5173"
wait
