#!/usr/bin/env bash
# Runs ClipForge as an app: ONE server on http://localhost:8000 that also serves the built screens (no Vite, no
# reload). The desktop shortcut (scripts/install_desktop.sh) calls this hidden; it works from a terminal too.
#
#   bash scripts/start.sh            build the screens if the sources changed, then run the server (foreground)
#   bash scripts/start.sh --stop     stop it (anything still running restarts by the usual rules: see docs/claude/core.md)
#   bash scripts/start.sh --status   running? + what is still being worked on
#   bash scripts/start.sh --build    only build the screens
#
# Output goes to backend/data/logs/server.log when there is no terminal or CLIPFORGE_LOG=1 (the shortcut sets it:
# its hidden WSL console counts as a terminal). PORT=8001 picks another port.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${PORT:-8000}"
FE="$ROOT/frontend"
DIST="$FE/dist"
DATA="$ROOT/backend/data"
LOG="$DATA/logs/server.log"
PIDFILE="$DATA/server.pid"
URL="http://127.0.0.1:$PORT"

running_pid() {  # the server this script started, if it is still alive
  [ -f "$PIDFILE" ] || return 1
  local pid
  pid=$(cat "$PIDFILE" 2>/dev/null) || return 1
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && tr '\0' ' ' <"/proc/$pid/cmdline" 2>/dev/null | grep -q uvicorn \
    && echo "$pid"
}

is_clipforge() {  # something on the port answers like ClipForge's API
  curl -s --max-time 8 "$URL/api/health" 2>/dev/null | grep -q '"api":"ok"'
}

needs_build() {
  [ -f "$DIST/index.html" ] || return 0
  [ -n "$(find "$FE/src" "$FE/index.html" "$FE/package.json" "$FE/vite.config.js" -newer "$DIST/index.html" \
    -print -quit 2>/dev/null)" ]
}

build_ui() {
  echo "Building ClipForge's screens…"
  cd "$FE"
  [ -d node_modules ] || npm ci --no-audit --no-fund
  npm run build
}

stop_server() {
  local pid pgid
  if ! pid=$(running_pid); then
    pid=$(pgrep -f "uvicorn app.main:app --host 127.0.0.1 --port $PORT" | head -1 || true)
  fi
  if [ -z "$pid" ]; then
    echo "ClipForge is not running."
    rm -f "$PIDFILE"
    return 0
  fi
  pgid=$(ps -o pgid= "$pid" | tr -d ' ')
  echo "Stopping ClipForge (pid $pid)…"
  kill -TERM "$pid" 2>/dev/null || true
  for _ in $(seq 40); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
  kill -0 "$pid" 2>/dev/null && kill -KILL "$pid" 2>/dev/null || true
  # helpers it started (ComfyUI, voice workers) share its process group: don't leave them holding the GPU
  if [ "$pgid" = "$pid" ]; then
    pkill -TERM -g "$pgid" 2>/dev/null || true
  fi
  rm -f "$PIDFILE"
  echo "Stopped."
}

case "${1:-}" in
  --stop) stop_server; exit 0 ;;
  --status)
    if is_clipforge; then
      echo "ClipForge is running: http://localhost:$PORT"
      curl -s --max-time 8 "$URL/api/activity" >"$DATA/.activity.json" && python3 - "$DATA/.activity.json" <<'PY' || true
import json, sys
a = json.load(open(sys.argv[1]))
print(f"{a['running']} running, {a['waiting']} waiting")
for item in a["items"]:
    print(f"  {item['state']:8} {item.get('kind_label', item['kind'])}: {item.get('label', item['id'])}")
for plan in a.get("scheduled", []):
    import time
    print(f"  planned  {time.strftime('%a %H:%M', time.localtime(plan['at']))}: {plan['label']}")
PY
      rm -f "$DATA/.activity.json"
    else
      echo "ClipForge is not running."
      exit 1
    fi
    exit 0 ;;
  --build) source "$ROOT/scripts/env.sh"; build_ui; exit 0 ;;
  "") ;;
  *) echo "Usage: bash scripts/start.sh [--stop | --status | --build]" >&2; exit 2 ;;
esac

mkdir -p "$DATA/logs"
if [ -n "${CLIPFORGE_LOG:-}" ] || [ ! -t 1 ]; then  # started by the shortcut: keep a log (the previous one is kept as server.log.1)
  [ -f "$LOG" ] && [ "$(stat -c %s "$LOG")" -gt 5000000 ] && mv -f "$LOG" "$LOG.1"
  exec >>"$LOG" 2>&1
fi
echo "=== ClipForge start $(date '+%Y-%m-%d %H:%M:%S') ==="

if is_clipforge; then
  echo "Already running on http://localhost:$PORT"
  exit 0
fi
if ss -ltnH "sport = :$PORT" 2>/dev/null | grep -q .; then
  echo "Port $PORT is used by another program. Close it, or start with PORT=8001." >&2
  exit 1
fi

source "$ROOT/scripts/env.sh"
if needs_build; then
  if ! (build_ui); then
    if [ -f "$DIST/index.html" ]; then
      echo "Build failed: the screens from the last successful build are used." >&2
    else
      echo "Build failed and there are no screens to show." >&2
      exit 1
    fi
  fi
fi

cd "$ROOT/backend"
echo $$ >"$PIDFILE"
echo "ClipForge → http://localhost:$PORT"
# exec: uvicorn keeps this PID (the pid file) and the hidden wsl.exe that started us stays alive with it, so WSL
# doesn't shut the distro down under a running server
exec uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --timeout-graceful-shutdown 3
