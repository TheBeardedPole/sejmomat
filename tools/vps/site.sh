#!/bin/bash
# Sejmomat's site from the VPS: fetch new data when due, build, search index, upload to Hostinger.
# Does what .github/workflows/update.yml does, but with state kept between runs:
#   - its own checkout (/opt/sejmomat-site), apart from the stream's (/opt/sejmomat) and the bot's work;
#   - the build is copied into a lasting folder (PUB) by checksum on the local disk, so files that did not
#     change keep their dates, and the upload to Hostinger compares dates and sizes instead of reading all
#     ~30,000 files on the shared server (--checksum made visitors' pages slow there);
#   - it builds whenever main has a commit not yet built, so a push goes live without a manual run.
# Run by sejmomat-site.service (every 10 minutes, sejmomat-site.timer), which keeps it off the stream's way:
# idle CPU policy (it gets only CPU the stream leaves), two cores at most, a memory cap.
#   site.sh            what is due: fetch on the sitting-day schedule, build if anything changed
#   site.sh rebuild    build and upload now, no fetch (as the workflow's "fetch" off)
#   site.sh fetch      fetch now, then build and upload
# Before anything is uploaded, tools/vps/checks.sh checks the build: every link and file, the data holds together and
# nothing readers see now on the published site disappears or changes sharply (tools/check_data.py, as update.yml
# does), the vote rule on every vote, a page of every kind in Chrome (as tests.yml's site job). A build that fails it is not
# uploaded, and its commit is not built again; the next commit is. A large change that is real (a club splitting):
#   sudo -u sejmomat touch /var/lib/sejmomat/site/skip-data-check   (the next run skips the comparison, once)
# Settings in /etc/sejmomat-site.env (see tools/vps/site-setup.sh).
set -euo pipefail

REPO=${SITE_REPO:-/opt/sejmomat-site}
STATE=${SITE_STATE:-/var/lib/sejmomat/site}
PUB="$STATE/pub"
MODE=${1:-auto}
BRANCH=${SITE_BRANCH:-main}   # another branch only to try the job out; data is pushed to that branch
mkdir -p "$STATE" "$PUB"
log() { echo "[site] $*"; }
now=$(date +%s)

cd "$REPO"
export GIT_SSH_COMMAND="ssh -i ${GIT_DEPLOY_KEY:-$HOME/.ssh/sejmomat_deploy} -o IdentitiesOnly=yes -o BatchMode=yes"
git fetch -q origin "$BRANCH"
git reset -q --hard "origin/$BRANCH"   # this checkout is the job's own: data it fetched is pushed before it ends

# Python packages: again only when requirements.txt changed
req=$(sha256sum requirements.txt | cut -d' ' -f1)
if [ "$(cat "$STATE/requirements" 2>/dev/null)" != "$req" ]; then
  log "installing requirements"
  .venv/bin/pip install -q -r requirements.txt pytest
  echo "$req" > "$STATE/requirements"
fi
PY=.venv/bin/python

# ---- fetch: hourly on a sitting day (HOURLY_HOURS), else at 22:00 and 5:30 around sittings, as the workflow
last_fetch=$(cat "$STATE/last-fetch" 2>/dev/null || echo 0)
fetch=no
case "$MODE" in
  fetch) fetch=yes ;;
  rebuild) ;;
  *)
    if [ "$($PY -m sejmomat.sitting_days hourly)" = true ]; then
      if [ $((now - last_fetch)) -ge 3300 ]; then fetch=yes; fi
    elif [ "$($PY -m sejmomat.sitting_days)" = true ]; then
      for slot in "05:30" "22:00"; do
        t=$(date -d "today $slot" +%s)
        if [ "$now" -ge "$t" ] && [ "$last_fetch" -lt "$t" ]; then fetch=yes; fi
      done
    fi ;;
esac

if [ "$fetch" = yes ]; then
  log "fetching"
  $PY -m sejmomat fetch
  echo "$now" > "$STATE/last-fetch"
  git add data
  if ! git diff --cached --quiet; then
    git -c user.name="Sejmomat VPS" -c user.email="sejmomat-vps@users.noreply.github.com" \
      commit -q -m "Aktualizacja danych $(date -u +%F)"
    for attempt in 1 2 3; do
      git pull -q --rebase origin "$BRANCH" && git push -q origin "HEAD:$BRANCH" && break
      log "push attempt $attempt failed"; sleep 20
    done
  fi
fi

# ---- build: whenever the commit is not the one last uploaded (a fetch's commit, or anything pushed to main)
head=$(git rev-parse HEAD)
if [ "$MODE" != rebuild ] && [ "$(cat "$STATE/built" 2>/dev/null)" = "$head" ]; then
  log "nothing new ($head)"
  exit 0
fi
# a commit whose build failed the data check waits for the next one (or a rebuild, or the skip flag)
if [ "$MODE" != rebuild ] && [ ! -f "$STATE/skip-data-check" ] && [ "$(cat "$STATE/check-failed" 2>/dev/null)" = "$head" ]; then
  log "data check failed for $head earlier: not built again until a new commit (see tools/check_data.py)"
  exit 0
fi
log "building $head"
t0=$(date +%s)
SITE_URL=${SITE_URL:-https://sejmomat.pl/} GA_MEASUREMENT_ID=${GA_MEASUREMENT_ID:-} $PY -m sejmomat build
# search index: Polish pages only (as the workflow; English search falls back to it)
mv site/en "$STATE/site-en"
npx -y pagefind@1 --site site >/dev/null
mv "$STATE/site-en" site/en
t1=$(date +%s)

# ---- the data check, before the build reaches the lasting folder the upload is made from
against=(--against "${SITE_URL:-https://sejmomat.pl/}")
if [ -f "$STATE/skip-data-check" ]; then
  log "skip-data-check: not compared with the published site this once"
  against=()
  rm -f "$STATE/skip-data-check"
fi
# all of what tests.yml's site job checks, and the vote rule on every vote (tools/vps/checks.sh)
if ! PY=$PY bash tools/vps/checks.sh site "${against[@]}" 2>&1 | sed 's/^/[site] /'; then
  echo "$head" > "$STATE/check-failed"
  log "checks failed: $head not uploaded"
  exit 1
fi
rm -f "$STATE/check-failed"

# into the lasting folder by content: unchanged files keep their date there
rsync -a --checksum --delete site/ "$PUB/" --stats | grep -E "^Number of regular files transferred|^Total transferred file size" | sed 's/^/[site] local: /'

# ---- upload to Hostinger by date and size; the first run (or after a reset) once by checksum
: "${SSH_HOST:?SSH_HOST missing in /etc/sejmomat-site.env}" "${SSH_USERNAME:?SSH_USERNAME missing}"
SSH_DIR=${SSH_DIR:-domains/sejmomat.pl/public_html/}
ssh_cmd="ssh -p ${SSH_PORT:-65002} -i ${SSH_KEY:-$HOME/.ssh/hostinger} -o StrictHostKeyChecking=yes -o BatchMode=yes -o ConnectTimeout=30"
compare=()
[ -f "$STATE/remote-synced" ] || compare=(--checksum)
# while the stream is on air its upload comes first: this one is held to ~12 Mbit/s
bw=()
if pgrep -u sejmomat -f "ffmpeg.*rtmp" >/dev/null; then bw=(--bwlimit=1500); log "stream on air: upload limited"; fi
for attempt in 1 2 3; do
  if rsync --rsync-path="nice -n 19 rsync" --recursive --links --times --compress --delete --delete-after \
      "${compare[@]}" "${bw[@]}" --exclude '.well-known/' --exclude 'srv/data/' --stats \
      -e "$ssh_cmd" "$PUB/" "$SSH_USERNAME@$SSH_HOST:$SSH_DIR" \
      | grep -E "^Number of regular files transferred|^Total transferred file size|^Number of deleted files" | sed 's/^/[site] upload: /'; then
    touch "$STATE/remote-synced"
    echo "$head" > "$STATE/built"
    log "done: build $((t1 - t0)) s, upload $(( $(date +%s) - t1 )) s"
    exit 0
  fi
  log "upload attempt $attempt failed"
  if [ "$attempt" -lt 3 ]; then sleep 60; fi
done
exit 1
