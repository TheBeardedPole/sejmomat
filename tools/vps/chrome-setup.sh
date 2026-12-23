#!/bin/sh
# Chrome for tools/check_pages.js on the VPS (tools/vps/checks.sh, run by site.sh and pr-check.sh): Chrome's headless
# build as Puppeteer downloads it, linked as /opt/sejmomat-pr/chrome, and puppeteer-core in /opt/sejmomat-pr/pp.
# Ubuntu's chromium is a snap, which system users such as sejmomat may not run. As root; again to update.
set -eu
install -d /opt/sejmomat-pr /opt/sejmomat-pr/pp
npm install -q --prefix /opt/sejmomat-pr/pp --no-audit --no-fund puppeteer-core@23 >/dev/null
got=$(cd /opt/sejmomat-pr && npx -y @puppeteer/browsers install chrome-headless-shell@stable --path /opt/sejmomat-pr/browsers \
  | tail -1 | cut -d' ' -f2)
[ -x "$got" ] || { echo "no Chrome downloaded"; exit 1; }
if ldd "$got" | grep -q "not found"; then
  echo "Chrome lacks libraries:"; ldd "$got" | grep "not found"; exit 1
fi
ln -sfn "$got" /opt/sejmomat-pr/chrome
chmod -R a+rX /opt/sejmomat-pr
echo "Chrome: $got"
