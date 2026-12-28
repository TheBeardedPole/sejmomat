#!/bin/bash
# The parallel run of the database on the stream's VPS (docs/dane.md, stage 3): fetches the Sejm's data into an SQLite
# database and compares it with the files GitHub's update commits. Nothing is published, uploaded or pushed, and the
# files stay what the site is built from.
#
# The stream comes first. This is called every 10 minutes (sejmomat-baza.timer) and works only
#   - after the stream: once it has been off air for 20 minutes, once per broadcast;
#   - and once a night (2:00-6:00 UTC) around sittings, after GitHub's evening update has the transcripts;
# and if the stream goes on air meanwhile, it stops at once and starts again after it. A stop loses nothing: every list,
# sitting, transcript day and print is written whole or not at all.
#   baza.sh          what is due
#   baza.sh due      only says whether something is ("stream", "night" or "no")
#   baza.sh now      now, unless the stream is on air
# Results in $STATE: last.txt (the latest comparison), changes.txt (what the latest fetch changed, from the database's
# history), history.log (a line per run). Set up by tools/vps/baza-setup.sh.
set -euo pipefail

REPO=${BAZA_REPO:-/opt/sejmomat-site}          # the site job's own checkout (that job is off; they share its lock)
STATE=${BAZA_STATE:-/var/lib/sejmomat/baza}
TOOLS=$(cd "$(dirname "$0")" && pwd)
DB="$STATE/sejmomat.db"
MODE=${1:-auto}
QUIET=1200          # seconds off air before starting: a restarted stream is back within a few minutes
RETRY=3600          # seconds between tries after a failure
now=${BAZA_NOW:-$(date +%s)}
mkdir -p "$STATE"
exec 3>&1
log() { echo "[baza] $*" >&3; }   # also from a step whose own output goes to a file
stamp() { stat -c %Y "$STATE/$1" 2>/dev/null || stat -f %m "$STATE/$1" 2>/dev/null || echo 0; }   # GNU, else macOS (the tests)
on_air() {   # the stream's own ffmpeg; if that cannot be told, it counts as on air
  local found=0
  pgrep -u "${BAZA_STREAM_USER:-sejmomat}" -f "ffmpeg.*rtmp" >/dev/null 2>&1 || found=$?
  [ "$found" != 1 ]
}

if on_air; then
  touch "$STATE/on-air"
  if [ "$MODE" = due ]; then echo no; else [ "$MODE" = auto ] || log "the stream is on air: not now"; fi
  exit 0
fi

cd "$REPO"
PY=.venv/bin/python
due() {
  local air done night
  air=$(stamp on-air); done=$(stamp "done"); night=$((now - now % 86400 + 2 * 3600))   # 2:00 UTC that day
  if [ $((now - air)) -lt $QUIET ] || [ $((now - $(stamp failed))) -lt $RETRY ]; then echo no
  elif [ "$air" -gt "$done" ]; then echo stream
  elif [ "$now" -ge "$night" ] && [ "$now" -lt $((night + 4 * 3600)) ] && [ "$done" -lt "$night" ] \
    && [ "${BAZA_SITTING:-$($PY -m sejmomat.sitting_days)}" = true ]; then echo night
  else echo no; fi
}
why=$([ "$MODE" = now ] && echo "by hand" || due)
if [ "$MODE" = due ]; then echo "$why"; exit 0; fi
[ "$why" != no ] || exit 0

# runs a step, and stops it (and this run) if the stream goes on air
step() {
  "$@" 3>&- &
  local pid=$!
  while kill -0 "$pid" 2>/dev/null; do
    if on_air; then
      kill "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
      touch "$STATE/on-air"
      log "the stream went on air: stopped, again after it"
      exit 0
    fi
    sleep "${BAZA_POLL:-5}"
  done
  wait "$pid"
}
failed() {   # a failed step's log is kept (the last 20), as the next run writes over it
  local kept
  touch "$STATE/failed"
  if [ -n "${2:-}" ] && [ -f "$STATE/$2" ]; then
    kept="failed-$(date -u +%Y%m%dT%H%M)-$2"; cp "$STATE/$2" "$STATE/$kept"
    tail -3 "$STATE/$2" | sed 's/^/[baza]   /' >&3
    ls -t "$STATE"/failed-*.log 2>/dev/null | tail -n +21 | xargs -r rm -f
  fi
  log "failed: $1${kept:+ (kept as $kept)}"
  echo "$(date -u +%FT%TZ) failed: $1${kept:+ ($kept)}" >> "$STATE/history.log"
  exit 1
}
latest() { step git fetch -q origin main && git reset -q --hard origin/main; }

log "starting ($why)"
t0=$(date +%s)
latest || failed "git"
req=$(sha256sum requirements.txt | cut -d' ' -f1)
installed=${BAZA_REQUIREMENTS:-/var/lib/sejmomat/site/requirements}   # the site job's note, as it is its .venv
if [ "$(cat "$installed" 2>/dev/null)" != "$req" ]; then
  step .venv/bin/pip install -q -r requirements.txt || failed "requirements"
  echo "$req" > "$installed"
fi

# the first run, or new tables: from the files (an existing database is kept until the new one is checked)
schema=$(sha256sum sejmomat/schema.sql | cut -d' ' -f1)
if [ ! -f "$DB" ] || [ "$(cat "$STATE/schema" 2>/dev/null)" != "$schema" ]; then
  log "importing the files into a new database"
  rm -f "$STATE/new.db"*
  step $PY tools/import_json.py "$STATE/new.db" > "$STATE/import.log" 2>&1 || failed "import (see import.log)" import.log
  rm -f "$DB-wal" "$DB-shm" "$STATE/seen.json"
  mv "$STATE/new.db" "$DB"
  echo "$schema" > "$STATE/schema"
fi
t1=$(date +%s)

log "fetching into the database"
since=$(date -u +%FT%T)
step env SEJMOMAT_DB="$DB" $PY -m sejmomat fetch > "$STATE/fetch.log" 2>&1 || failed "fetch (see fetch.log)" fetch.log
grep -E "not (updated|fetched)" "$STATE/fetch.log" | sed 's/^/[baza] /' || true
# what this fetch changed (the database's history): changes.txt, and its first line in the log
step env SEJMOMAT_DB="$DB" $PY -m sejmomat zmiany --od "$since" > "$STATE/changes.txt" 2>&1 || failed "the changes" changes.txt
log "changed: $(head -1 "$STATE/changes.txt")"
t2=$(date +%s)

# GitHub may have committed newer files meanwhile
latest || failed "git"
step env PYTHONPATH="$REPO" $PY "$TOOLS/compare_db.py" "$DB" --seen "$STATE/seen.json" > "$STATE/last.new" 2> "$STATE/compare.log" \
  || failed "comparison (see compare.log)" compare.log
mv "$STATE/last.new" "$STATE/last.txt"
touch "$STATE/done"
rm -f "$STATE/failed"
sed 's/^/[baza] /' "$STATE/last.txt"
log "done: import $((t1 - t0)) s, fetch $((t2 - t1)) s, comparison $(($(date +%s) - t2)) s"
echo "$(date -u +%FT%TZ) $why, $(git rev-parse --short HEAD): $(head -1 "$STATE/last.txt"); fetched: $(head -1 "$STATE/changes.txt")" >> "$STATE/history.log"
