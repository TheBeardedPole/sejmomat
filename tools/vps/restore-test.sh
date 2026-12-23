#!/bin/bash
# The weekly test of the backups (docs/dane.md, B 7): the latest one on the hosting account is downloaded, unpacked,
# checked whole (integrity_check), and the site is built from it in a scratch checkout of main and checked
# (check_site.py, check_data.py). Its result, passed or failed, goes to $REPORTS for the Discord bot.
#
# Called every hour (sejmomat-restore-test.timer); works once a week, never while the stream is on air (a build under
# way stops if it goes on air, and the test is done again after it), under site.sh's lock.
#   restore-test.sh        what is due
#   restore-test.sh now    now, unless the stream is on air
# Until the switch the backups are of the parallel run's database, which trails the published site: the build is not
# compared with it (RESTORE_AGAINST=1 does, from the switch on). Settings in /etc/sejmomat-site.env, as backup.sh.
set -euo pipefail

STATE=${RESTORE_STATE:-/var/lib/sejmomat/restore}
REPORTS=${SEJMOMAT_REPORTS:-/var/lib/sejmomat/reports}
REMOTE=${BACKUP_REMOTE_DIR:-domains/sejmomat.pl/backup}
SLUG=${RESTORE_REPO:-TheBeardedPole/sejmomat}
EVERY=$((7 * 86400 - 3600))
MODE=${1:-auto}
now=${RESTORE_NOW:-$(date +%s)}
log() { echo "[restore] $*"; }
mkdir -p "$STATE" "$REPORTS"

on_air() {   # the stream's own ffmpeg; if that cannot be told, it counts as on air
  local found=0
  pgrep -u "${RESTORE_STREAM_USER:-sejmomat}" -f "ffmpeg.*rtmp" >/dev/null 2>&1 || found=$?
  [ "$found" != 1 ]
}
if on_air; then
  [ "$MODE" = auto ] || log "the stream is on air: not now"
  exit 0
fi
stamp() { stat -c %Y "$STATE/$1" 2>/dev/null || echo 0; }
if [ "$MODE" = auto ]; then
  [ $((now - $(stamp passed))) -ge $EVERY ] || exit 0
  [ $((now - $(stamp failed))) -ge 86400 ] || exit 0   # after a failure, again the next day
fi

# runs a step, and stops it (and this run) if the stream goes on air
step() {
  setsid "$@" &
  local pid=$!
  while kill -0 "$pid" 2>/dev/null; do
    if on_air; then
      kill -- "-$pid" 2>/dev/null || kill "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
      log "the stream went on air: stopped, again after it"
      exit 0
    fi
    sleep "${RESTORE_POLL:-5}"
  done
  wait "$pid"
}
report() { printf '%s\n' "$1" > "$REPORTS/restore-$(date -u -d "@$now" +%F).txt"; }
failed() {
  log "failed: $1"
  touch -d "@$now" "$STATE/failed"
  report "Test kopii bazy się nie udał: $1 (log: $STATE/test.log)"
  exit 1
}

: "${SSH_HOST:?no SSH_HOST (/etc/sejmomat-site.env)}" "${SSH_USERNAME:?no SSH_USERNAME}"
ssh_cmd=(ssh -p "${SSH_PORT:-65002}" -i "${SSH_KEY:-$HOME/.ssh/hostinger}" -o StrictHostKeyChecking=yes -o BatchMode=yes
         -o ConnectTimeout=30)
: > "$STATE/test.log"
latest=$("${ssh_cmd[@]}" "$SSH_USERNAME@$SSH_HOST" "cd $REMOTE 2>/dev/null && ls sejmomat-*.db.zst" | sort | tail -1) \
  || failed "the hosting could not be reached"
[ -n "$latest" ] || failed "no backup on the hosting"
log "testing $latest"
rm -f "$STATE/test.db" "$STATE/test.db.zst"
step rsync --times -e "${ssh_cmd[*]}" "$SSH_USERNAME@$SSH_HOST:$REMOTE/$latest" "$STATE/test.db.zst" >> "$STATE/test.log" 2>&1 \
  || failed "the download"
step zstd -q -d --rm "$STATE/test.db.zst" -o "$STATE/test.db" >> "$STATE/test.log" 2>&1 || failed "unpacking"
[ "$(sqlite3 "$STATE/test.db" "PRAGMA integrity_check")" = ok ] || failed "the database is damaged (integrity_check)"

# the site from it, built by main's code in a checkout of its own
repo="$STATE/repo"
[ -d "$repo/.git" ] || git clone -q "https://github.com/$SLUG.git" "$repo"
cd "$repo"
step git fetch -q origin main >> "$STATE/test.log" 2>&1 || failed "git"
git checkout -q -f --detach origin/main && git clean -qfdx -e .venv -e site
[ -x .venv/bin/python ] || python3 -m venv .venv
req=$(sha256sum requirements.txt | cut -d' ' -f1)
if [ "$(cat "$STATE/requirements" 2>/dev/null)" != "$req" ]; then
  step .venv/bin/pip install -q -r requirements.txt >> "$STATE/test.log" 2>&1 || failed "requirements"
  echo "$req" > "$STATE/requirements"
fi
# a backup made before a change to the tables cannot be built by the code after it: say so plainly
held=$(sqlite3 "$STATE/test.db" "PRAGMA user_version")
need=$(sed -n 's/^PRAGMA user_version = \([0-9]*\);.*/\1/p' sejmomat/schema.sql)
[ "$held" = "$need" ] || failed "$latest has the tables of version $held, main's code needs $need (the parallel run makes the database again at its next run)"
t0=$(date +%s)
step env SEJMOMAT_DB="$STATE/test.db" .venv/bin/python -m sejmomat build >> "$STATE/test.log" 2>&1 \
  || failed "the build: $(tail -1 "$STATE/test.log")"
step .venv/bin/python tools/check_site.py site >> "$STATE/test.log" 2>&1 || failed "check_site: $(tail -1 "$STATE/test.log")"
against=()
[ -z "${RESTORE_AGAINST:-}" ] || against=(--against "${SITE_URL:-https://sejmomat.pl/}")
step env SEJMOMAT_DB="$STATE/test.db" .venv/bin/python tools/check_data.py site "${against[@]}" >> "$STATE/test.log" 2>&1 \
  || failed "check_data: $(tail -1 "$STATE/test.log")"
built=$(grep "^site built" "$STATE/test.log" | tail -1)
rm -f "$STATE/test.db" "$STATE/failed"
touch -d "@$now" "$STATE/passed"
log "passed: $latest, ${built#site built: }, $(( ($(date +%s) - t0) / 60 )) min"
report "Test kopii bazy: $latest odtworzona, strona zbudowana i sprawdzona (${built#site built: })."
