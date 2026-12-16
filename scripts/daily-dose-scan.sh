#!/usr/bin/env bash
set -euo pipefail
export TZ=Asia/Kolkata
cd "$(dirname "$0")/.."
export PATH="$HOME/miniconda3/envs/clipforge/bin:$PATH"
out=backend/data/daily_dose/scans
mkdir -p "$out"
day=$(date +%F)
exec 9>"$out/.lock"
flock -n 9 || exit 0
[[ ! -s "$out/$day.md" ]] || exit 0
cli=$(command -v codex || find "$HOME/.vscode-server/extensions" -path '*/openai.chatgpt-*/bin/linux-x86_64/codex' -type f | sort -V | tail -1)
[[ -x "$cli" ]] || { echo "Codex CLI unavailable" >&2; exit 1; }
leads="$out/leads-$day.txt"  # feeds read from this machine: the sandboxed agent cannot fetch them itself
(cd backend && python -m app.social.daily_dose --leads 36) >"$leads" 2>&1 || echo "leads fetch failed" >>"$leads"
temp=$(mktemp "$out/.scan.XXXXXX")
trap 'rm -f "$temp"' EXIT
"$cli" --search exec --ephemeral --sandbox read-only -o "$temp" "Today is $day IST. Run ClipForge Daily Dose scan only for #someofithappensonlyinindia. Follow docs/daily-dose-research.md steps 1 and 2, approved sources only. Authorized to scan despite waiting or done status. Run --sources and use its five channel themes, search phrases and lead pages. Read $leads first: the last 36 hours of headlines from every lead feed, fetched from this machine (a headline is a lead; open the outlet article before citing it). Search every theme and lane. Skip birthdays and routine events. Label each pick with one theme and prefer variety across the last seven reports. Return a dated Markdown report, direct source links and original Hinglish hooks, recommend a story and format, then stop. No draft, posting, external messages or Claude calls. If blocked, explain the failure." >/dev/null
test -s "$temp"
mv "$temp" "$out/$day.md"
