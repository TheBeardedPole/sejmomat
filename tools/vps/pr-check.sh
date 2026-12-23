#!/bin/bash
# Checks each open pull request with the real data on the stream's VPS (docs/dane.md, B 4 and 7), before it is merged:
# the pull request merged with main is built from the whole term in a scratch checkout, tools/vps/checks.sh runs on it
# (links, the data and a comparison with the published site, the vote rule on every vote, pages in Chrome), and the
# result goes on the pull request's head commit as the status "site (real data)".
#
# The stream comes first, as for baza.sh: nothing is started while it is on air, a check under way is stopped if it
# goes on air (and done again after it), and the service shares site.sh's lock, so two builds never run at once.
# Building runs the pull request's code here, so only pull requests from this repository's own branches by its
# owner, members or collaborators are built; any other gets a status saying so and is not built.
#   pr-check.sh           every open pull request whose head has not been checked yet
#   pr-check.sh 64        that one now, built even if nothing the build reads changed (unless the stream is on air)
# Until the switch (stage 5) the build reads the data files on main, which GitHub's update keeps current; the
# database here is fetched only after the stream, so a build from it would trail the published site. PR_CHECK_DB names
# a database to build from instead. Set up by tools/vps/pr-setup.sh; the token in /etc/sejmomat-github-status.env.
set -euo pipefail

SLUG=${PR_CHECK_REPO:-TheBeardedPole/sejmomat}
WORK=${PR_CHECK_STATE:-/var/lib/sejmomat/pr}
TOOLS=$(cd "$(dirname "$0")" && pwd)
SITE_URL=${SITE_URL:-https://sejmomat.pl/}
CONTEXT="site (real data)"
ONLY=${1:-}
DRY=${PR_CHECK_DRY:-}   # set: statuses are printed, not posted (to try it out with any token, or none)
[ -n "$DRY" ] || : "${SEJMOMAT_STATUS_TOKEN:?no SEJMOMAT_STATUS_TOKEN (/etc/sejmomat-github-status.env)}"
TOKEN=${SEJMOMAT_STATUS_TOKEN:-${GH_TOKEN:-}}
unset SEJMOMAT_STATUS_TOKEN   # nothing this starts (the pull request's code) is given it
mkdir -p "$WORK/done" "$WORK/logs"
log() { echo "[pr] $*"; }
on_air() {   # the stream's own ffmpeg; if that cannot be told, it counts as on air
  local found=0
  pgrep -u "${PR_CHECK_STREAM_USER:-sejmomat}" -f "ffmpeg.*rtmp" >/dev/null 2>&1 || found=$?
  [ "$found" != 1 ]
}
auth=()
[ -z "$TOKEN" ] || auth=(-H "Authorization: Bearer $TOKEN")
unset GH_TOKEN
api() { curl -sS --fail-with-body --max-time 60 "${auth[@]}" \
          -H "Accept: application/vnd.github+json" -H "X-GitHub-Api-Version: 2022-11-28" "$@"; }
status() {   # sha state description
  if [ -n "$DRY" ]; then log "status ${1:0:8}: $2, $3"; return; fi
  local body
  body=$(python3 -c 'import json, sys; print(json.dumps({"state": sys.argv[1], "context": sys.argv[2],
    "description": sys.argv[3][:140]}))' "$2" "$CONTEXT" "$3")
  api -X POST -d "$body" "https://api.github.com/repos/$SLUG/statuses/$1" >/dev/null
}

if on_air; then
  [ -z "$ONLY" ] || log "the stream is on air: not now"
  exit 0
fi

# open pull requests into main: number, head commit, whether it may be built
prs=$(api "https://api.github.com/repos/$SLUG/pulls?state=open&base=main&per_page=100" | python3 -c '
import json, sys
slug = sys.argv[1]
for p in json.load(sys.stdin):
    own = (p["head"]["repo"] or {}).get("full_name") == slug
    trusted = p["author_association"] in ("OWNER", "MEMBER", "COLLABORATOR")
    print(p["number"], p["head"]["sha"], "yes" if own and trusted else "no")
' "$SLUG")

# runs a step, and stops it (and this run) if the stream goes on air; the check is then done again after it
step() {
  setsid "$@" &   # a group of its own, so Chrome and the build go with it
  local pid=$!
  while kill -0 "$pid" 2>/dev/null; do
    if on_air; then
      kill -- "-$pid" 2>/dev/null || kill "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
      log "the stream went on air: stopped, again after it"
      [ -z "${sha:-}" ] || status "$sha" pending "Waiting for the stream to end"
      exit 0
    fi
    sleep "${PR_CHECK_POLL:-5}"
  done
  wait "$pid"
}

check() {   # number sha
  local n=$1 sha=$2 out="$WORK/logs/$1-${2:0:8}.log" repo="$WORK/repo" t0
  t0=$(date +%s)
  log "#$n ${sha:0:8}: building"
  status "$sha" pending "Building with the real data"
  [ -d "$repo/.git" ] || git clone -q "https://github.com/$SLUG.git" "$repo"
  cd "$repo"
  : > "$out"
  if ! step git fetch -q -f origin main "+refs/pull/$n/head:refs/remotes/pr/$n" >> "$out" 2>&1; then
    log "#$n: git fetch failed"; return 0   # tried again in 10 minutes
  fi
  if [ "$(git rev-parse "refs/remotes/pr/$n")" != "$sha" ]; then
    log "#$n: its head moved meanwhile"; return 0
  fi
  git reset -q --hard && git clean -qfdx -e .venv -e site
  git checkout -q -f --detach origin/main
  if ! git -c user.name=pr-check -c user.email=pr-check@localhost merge -q --no-edit "$sha" >> "$out" 2>&1; then
    git merge --abort 2>/dev/null || true
    status "$sha" failure "Conflicts with main: not built"
    touch "$WORK/done/$sha"; log "#$n: conflicts with main"; return 0
  fi
  if [ -z "$ONLY" ] && [ "$(git diff --name-only origin/main HEAD | python3 tools/ci_scope.py || echo true)" = false ]; then
    status "$sha" success "Nothing the build reads changed"
    touch "$WORK/done/$sha"; log "#$n: nothing the build reads changed"; return 0
  fi

  # its own Python packages, apart from the site job's
  [ -x .venv/bin/python ] || python3 -m venv .venv
  local req
  req=$(sha256sum requirements.txt | cut -d' ' -f1)
  if [ "$(cat "$WORK/requirements" 2>/dev/null)" != "$req" ]; then
    step .venv/bin/pip install -q -r requirements.txt pytest >> "$out" 2>&1 || { fail "$n" "$sha" "Requirements could not be installed"; return 0; }
    echo "$req" > "$WORK/requirements"
  fi
  local db=()
  [ -z "${PR_CHECK_DB:-}" ] || db=(env "SEJMOMAT_DB=$PR_CHECK_DB")
  if ! step "${db[@]}" env SITE_URL="$SITE_URL" .venv/bin/python -m sejmomat build >> "$out" 2>&1; then
    fail "$n" "$sha" "The build failed: $(tail -1 "$out")"; return 0
  fi
  local checks="$TOOLS/checks.sh"
  [ ! -f tools/vps/checks.sh ] || checks=tools/vps/checks.sh   # the pull request's own, if it changes them
  if ! step "${db[@]}" env PY=.venv/bin/python bash "$checks" site --against "$SITE_URL" >> "$out" 2>&1; then
    # the check that failed, and the first two lines it wrote (the problem; a trace comes after it)
    fail "$n" "$sha" "$(grep '^\[checks\]' "$out" | tail -1 | sed 's/^\[checks\] //') failed: $(awk '
      /^\[checks\]/ { got = ""; n = 0; next }
      NF && n < 2 { got = got (n ? " " : "") $0; n++ }
      END { print got }' "$out" | tr -s ' ')"
    return 0
  fi
  local took=$(( ($(date +%s) - t0 + 59) / 60 ))
  status "$sha" success "Built from the whole term and checked in $took min"
  touch "$WORK/done/$sha"
  log "#$n ${sha:0:8}: passed ($took min)"
}

fail() {   # number sha description
  status "$2" failure "$3"
  touch "$WORK/done/$2"
  log "#$1 ${2:0:8}: $3 (log: $WORK/logs/$1-${2:0:8}.log)"
}

while read -r n sha ok; do
  [ -n "$n" ] || continue
  if [ -n "$ONLY" ]; then
    [ "$n" = "$ONLY" ] || continue
  elif [ -f "$WORK/done/$sha" ]; then
    continue
  fi
  if [ "$ok" != yes ]; then
    status "$sha" pending "Not built: only branches of this repository by its collaborators are"
    touch "$WORK/done/$sha"
    continue
  fi
  check "$n" "$sha"
done <<< "$prs"

# logs and marks of a month ago go
find "$WORK/logs" "$WORK/done" -type f -mtime +30 -delete
