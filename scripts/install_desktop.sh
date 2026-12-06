#!/usr/bin/env bash
# Puts ClipForge on the Windows desktop: a "ClipForge" shortcut (desktop + Start menu) that starts the server in WSL
# and opens the app in its own Edge window, and "Stop ClipForge" (Start menu). Run inside WSL, once; again after
# moving the repo or editing scripts/desktop/.
#
#   bash scripts/install_desktop.sh              install / update
#   bash scripts/install_desktop.sh --remove     remove the shortcuts and %LOCALAPPDATA%\ClipForge
#   PORT=8001 bash scripts/install_desktop.sh    another port
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${PORT:-8000}"
DISTRO="${WSL_DISTRO_NAME:-}"
if [ -z "$DISTRO" ] || ! command -v powershell.exe >/dev/null || ! command -v wslpath >/dev/null; then
  echo "Run this inside WSL with Windows interop on (powershell.exe must be reachable)." >&2
  exit 1
fi

cd /mnt/c  # cmd.exe / powershell.exe complain about a \\wsl.localhost working directory
LOCAL_WIN=$(cmd.exe /c "echo %LOCALAPPDATA%" 2>/dev/null | tr -d '\r')
DEST_WIN="$LOCAL_WIN\\ClipForge"
DEST=$(wslpath -u "$DEST_WIN")

if [ "${1:-}" = "--remove" ]; then
  if [ -f "$DEST/shortcuts.ps1" ]; then
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$DEST_WIN\\shortcuts.ps1" -Remove
  fi
  rm -rf "$DEST"
  echo "Removed the ClipForge shortcuts and $DEST_WIN."
  exit 0
fi

mkdir -p "$DEST"
for name in ClipForge.ps1 Stop-ClipForge.ps1 shortcuts.ps1; do
  # Windows PowerShell 5.1 reads BOM-less scripts as ANSI: they are ASCII; CRLF for Notepad's sake
  sed -e "s|__DISTRO__|$DISTRO|g" -e "s|__REPO__|$ROOT|g" -e "s|__PORT__|$PORT|g" -e 's/$/\r/' \
    "$ROOT/scripts/desktop/$name" >"$DEST/$name"
done

set +u
source "$ROOT/scripts/env.sh" >/dev/null 2>&1 || true  # Pillow from the clipforge env for the icons
set -u
python "$ROOT/scripts/desktop/make_icon.py" "$DEST" || echo "(icons not made: the shortcuts get PowerShell's icon)"

echo "Shortcuts:"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$DEST_WIN\\shortcuts.ps1" -Dir "$DEST_WIN" | tr -d '\r' \
  | sed 's/^/  /'
echo "Launcher files: $DEST_WIN"
echo "Open ClipForge from the desktop or the Start menu. The first start builds the screens (about a minute)."
