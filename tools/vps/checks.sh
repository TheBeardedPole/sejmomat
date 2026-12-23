#!/bin/bash
# The checks a build of the whole term passes on the VPS (docs/dane.md, B 4): before site.sh uploads it, and before
# pr-check.sh marks a pull request as passing. All of what tests.yml's site job runs, and the vote rule on every vote.
#   checks.sh SITE [--against URL]        from the checkout whose build SITE is; stops at the first that fails
# PY (default .venv/bin/python, with pytest), CHROME_PATH (default /opt/sejmomat-pr/chrome) and PUPPETEER (a folder with
# node_modules/puppeteer-core, default /opt/sejmomat-pr/pp) as tools/vps/chrome-setup.sh installs them.
set -euo pipefail
site=$1; shift
PY=${PY:-.venv/bin/python}
say() { echo "[checks] $*"; }

say "links and files"
$PY tools/check_site.py "$site"
say "the data"
$PY tools/check_data.py "$site" "$@"
say "the vote rule in the browser's script, on every vote"
SEJMOMAT_DATA=${SEJMOMAT_DATA:-data} $PY -m pytest -q -p no:cacheprovider tests/test_votes.py
say "pages in Chrome"
CHROME_PATH=${CHROME_PATH:-/opt/sejmomat-pr/chrome} NODE_PATH="${PUPPETEER:-/opt/sejmomat-pr/pp}/node_modules" \
  node tools/check_pages.js "$site"
