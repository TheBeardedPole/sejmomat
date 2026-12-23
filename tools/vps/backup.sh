#!/bin/bash
# The database's nightly backup to the website's hosting account (docs/dane.md, B 2 and 7): a copy made while it is in
# use (sqlite3 .backup), checked (quick_check), compressed (zstd) and sent with the SSH login site.sh uploads with, into
# domains/sejmomat.pl/backup/ (outside public_html: never served, and the site's upload, whose --delete covers only
# public_html, never touches it). Kept there: the last 7 days, and the first copy of each month for 12 months.
#
# Called every hour (sejmomat-backup.timer); works once a day, from 0:00 UTC, never while the stream is on air (the copy
# and its upload wait for it to end), under site.sh's lock. A failure goes to $REPORTS for the Discord bot.
#   backup.sh            what is due
#   backup.sh now        now, unless the stream is on air
#   backup.sh keep       reads backup names on stdin, prints those to delete (the rule above)
# Settings in /etc/sejmomat-site.env (SSH_HOST, SSH_PORT, SSH_USERNAME as site.sh); BACKUP_DB (default the parallel
# run's database, until the switch), BACKUP_LIMIT_MB (3500: the backups' share of the account; over it, none is sent).
set -euo pipefail

DB=${BACKUP_DB:-/var/lib/sejmomat/baza/sejmomat.db}
STATE=${BACKUP_STATE:-/var/lib/sejmomat/backup}
REPORTS=${SEJMOMAT_REPORTS:-/var/lib/sejmomat/reports}
REMOTE=${BACKUP_REMOTE_DIR:-domains/sejmomat.pl/backup}
LIMIT_MB=${BACKUP_LIMIT_MB:-3500}
DAYS=7
MONTHS=12
MODE=${1:-auto}
now=${BACKUP_NOW:-$(date +%s)}
today=$(date -u -d "@$now" +%F)
log() { echo "[backup] $*"; }

# the names to delete, of those given (sejmomat-YYYY-MM-DD.db.zst): all but the latest DAYS, and the first of each of
# the latest MONTHS months
keep() {
  sort -u | awk -v days="$DAYS" -v months="$MONTHS" '
    /^sejmomat-[0-9]{4}-[0-9]{2}-[0-9]{2}\.db\.zst$/ { names[++n] = $0 }
    END {
      for (i = n; i >= 1; i--) {
        month = substr(names[i], 10, 7)
        if (n - i < days) kept[i] = 1
        first[month] = i                     # going back, the last one seen is the first of its month
      }
      seen = 0
      for (i = n; i >= 1; i--) {
        month = substr(names[i], 10, 7)
        if (!(month in counted)) { counted[month] = 1; seen++ }
        if (first[month] == i && seen <= months) kept[i] = 1
      }
      for (i = 1; i <= n; i++) if (!(i in kept)) print names[i]
    }'
}
if [ "$MODE" = keep ]; then keep; exit 0; fi

mkdir -p "$STATE" "$REPORTS"
on_air() {   # the stream's own ffmpeg; if that cannot be told, it counts as on air
  local found=0
  pgrep -u "${BACKUP_STREAM_USER:-sejmomat}" -f "ffmpeg.*rtmp" >/dev/null 2>&1 || found=$?
  [ "$found" != 1 ]
}
if on_air; then
  [ "$MODE" = auto ] || log "the stream is on air: not now"
  exit 0
fi
if [ "$MODE" = auto ] && [ -f "$STATE/done-$today" ]; then exit 0; fi
if [ "$MODE" = auto ] && [ -f "$STATE/failed-$today" ] && [ $((now - $(stat -c %Y "$STATE/failed-$today"))) -lt 10800 ]; then
  exit 0   # after a failure, again in three hours
fi

failed() {
  log "failed: $1"
  touch -d "@$now" "$STATE/failed-$today"
  printf 'Kopia bazy %s się nie udała: %s\n' "$today" "$1" > "$REPORTS/backup-$today.txt"
  rm -f "$STATE/copy.db" "$STATE/copy.db.zst"
  exit 1
}

: "${SSH_HOST:?no SSH_HOST (/etc/sejmomat-site.env)}" "${SSH_USERNAME:?no SSH_USERNAME}"
[ -f "$DB" ] || failed "no database at $DB"
ssh_cmd=(ssh -p "${SSH_PORT:-65002}" -i "${SSH_KEY:-$HOME/.ssh/hostinger}" -o StrictHostKeyChecking=yes -o BatchMode=yes
         -o ConnectTimeout=30)
remote() { "${ssh_cmd[@]}" "$SSH_USERNAME@$SSH_HOST" "$@"; }
name="sejmomat-$today.db.zst"

log "copying $DB"
rm -f "$STATE/copy.db" "$STATE/copy.db.zst"
sqlite3 "$DB" ".backup '$STATE/copy.db'" || failed "the copy"
[ "$(sqlite3 "$STATE/copy.db" "PRAGMA quick_check")" = ok ] || failed "the copy is damaged (quick_check)"
nice -n 19 zstd -q -10 -T2 --rm "$STATE/copy.db" -o "$STATE/copy.db.zst" || failed "compression"
size=$(stat -c %s "$STATE/copy.db.zst")

held=$(remote "mkdir -p $REMOTE && cd $REMOTE && find . -maxdepth 1 -name 'sejmomat-*.db.zst' -printf '%f %s\n'") \
  || failed "the hosting could not be reached"
# what stays after this one is added and the rule applied, against the limit
gone=$( { echo "$held" | cut -d' ' -f1; echo "$name"; } | grep . | keep)
total=$(echo "$held" | awk -v gone="$gone" -v name="$name" -v size="$size" '
  BEGIN { n = split(gone, g, "\n"); for (i = 1; i <= n; i++) drop[g[i]] = 1 }
  NF == 2 && !($1 in drop) && $1 != name { sum += $2 }
  END { print int((sum + size) / 1048576) }')
[ "$total" -le "$LIMIT_MB" ] || failed "the backups would take $total MB, over BACKUP_LIMIT_MB ($LIMIT_MB)"

log "sending $name ($((size / 1048576)) MB)"
rsync --times --partial -e "${ssh_cmd[*]}" "$STATE/copy.db.zst" "$SSH_USERNAME@$SSH_HOST:$REMOTE/$name" \
  || { sleep 60; rsync --times --partial -e "${ssh_cmd[*]}" "$STATE/copy.db.zst" "$SSH_USERNAME@$SSH_HOST:$REMOTE/$name"; } \
  || failed "the upload"
for old in $gone; do
  [ "$old" = "$name" ] || remote "rm -f $REMOTE/$old" || log "could not delete $old"
done
mv "$STATE/copy.db.zst" "$STATE/latest.db.zst"   # the latest also here, for a quick restore
rm -f "$STATE"/done-* "$STATE"/failed-*
touch "$STATE/done-$today"
log "done: $name, $total MB of backups on the hosting${gone:+, deleted: $(echo $gone)}"
