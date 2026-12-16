#!/usr/bin/env bash
# Scheduled drafting for Daily Dose and Release Watch (systemd timers in scripts/systemd/). Codex researches and
# writes checked drafts into the series inbox; you only review, Confirm and draw them in Social. Nothing is drawn or
# posted. Every new draft is re-checked here: one that fails --check is moved to data/<series>/auto/rejected/.
# Usage: social-auto-draft.sh daily-dose|release-watch   (log: backend/data/<series>/auto/<date>.log)
set -euo pipefail
export TZ=Asia/Kolkata
series=${1:?daily-dose or release-watch}
cd "$(dirname "$0")/../backend"
export PATH="$HOME/miniconda3/envs/clipforge/bin:$PATH"
case $series in
  daily-dose) module=app.social.daily_dose; data=data/daily_dose ;;
  release-watch) module=app.social.release_watch; data=data/release_watch ;;
  *) echo "unknown series: $series" >&2; exit 2 ;;
esac
day=$(date +%F)
auto=$data/auto
mkdir -p "$auto" "$data/inbox"
log=$auto/$day.log
exec 9>"$auto/.lock"
flock -n 9 || exit 0
[[ ! -e "$auto/$day.done" ]] || exit 0
exec >>"$log" 2>&1
echo "== $(date '+%F %T') $series"

status=$(python -m "$module" --status)
echo "$status" | head -3
next=$(echo "$status" | sed -n 's/^next: //p')
waiting=$(echo "$status" | grep -c '^waiting:' || true)
if [[ $series == release-watch && ( $next == post_waiting || $next == done_today ) ]]; then
  echo "skip: $next"; touch "$auto/$day.done"; exit 0
fi
if [[ $series == daily-dose && ( $next == done_today || $waiting -ge 3 ) ]]; then
  echo "skip: $next, $waiting waiting"; touch "$auto/$day.done"; exit 0
fi

cli=$(command -v codex || find "$HOME/.vscode-server/extensions" -path '*/openai.chatgpt-*/bin/linux-x86_64/codex' -type f | sort -V | tail -1)
[[ -x "$cli" ]] || { echo "Codex CLI unavailable"; exit 1; }

common="Today is $day IST. You run unattended: nobody answers questions, so never ask; decide as the procedure's
recommendation says. Work in backend/. Write ONLY the files named below. Never draw pages, post, send messages,
change settings or edit code or docs. Run --check on every file you write until it prints ok; if one cannot pass,
delete it and say why. End with a short Markdown report: what you wrote, why, and anything the user must look at."
if [[ $series == daily-dose ]]; then
  scan=data/daily_dose/scans/$day.md
  task="ClipForge Daily Dose, scheduled drafting. Follow docs/daily-dose-research.md (its procedure, 'Several options
at once' and 'Look of the post') and docs/daily-dose/prompts/write.md, approved sources only. Start from today's scan
report $scan if it exists (read every page you cite again; a report is never a source), else research as in steps 1-2;
data/daily_dose/scans/leads-$day.txt holds today's headlines from every lead feed, fetched from this machine.
Write 2-3 options, each its own backend/data/daily_dose/inbox/<id>.json (researched_by: codex), different stories and
themes, never one in --covered or already in the inbox. Follow the cast rotation from --status. Review each against
docs/daily-dose/prompts/appeal.md and save it as its editorial (by: codex); drop an option the review says to replace.
For the look: run --layouts on each and set poster.layout to the first layout it lists after classic, and
poster.single true when it says a single image is possible."
else
  task="ClipForge Release Watch, scheduled drafting. Follow docs/release-watch-research.md, approved sources only. Run
--status, --covered, --backlog and --sources. Skip the Gmail newsletter tips (no connector here). Sweep every lane for
the last 7 days, read each official page you cite, score with the rubric, write data/release_watch/shortlist.json
and run --shortlist data/release_watch/shortlist.json --by codex. Then write the top-scoring candidate as
backend/data/release_watch/inbox/<id>.json (researched_by: codex), in plain English only, never romanized Hindi. A
maker not on the approved list is never drafted: name it in the report instead."
fi

before=$(ls "$data/inbox")
report=$(mktemp "$auto/.report.XXXXXX")
trap 'rm -f "$report"' EXIT
cd ..
"$cli" --search exec --ephemeral --sandbox workspace-write -C "$PWD" -o "$report" "$task

$common" >/dev/null || echo "codex exited with $?"
cd backend
cp "$report" "$auto/$day.md" 2>/dev/null || true

mkdir -p "$auto/rejected"
for file in "$data"/inbox/*.json; do
  name=$(basename "$file")
  grep -qxF "$name" <<<"$before" && continue
  if python -m "$module" --check "$file" | grep -q '^ok'; then
    echo "drafted: $name"
  else
    python -m "$module" --check "$file" || true
    mv "$file" "$auto/rejected/$name"
    echo "rejected (failed --check): $name"
  fi
done
touch "$auto/$day.done"
echo "== done $(date '+%T')"
