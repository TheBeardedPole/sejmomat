#!/bin/sh
# Sets up the real-data checks of pull requests (tools/vps/pr-check.sh) on the stream's VPS, beside site-setup.sh's
# user, which must exist. As root, from a checkout or a copy of this folder; safe while the stream is on air, and again
# to update:
#   sh tools/vps/pr-setup.sh
# Needs /etc/sejmomat-github-status.env (SEJMOMAT_STATUS_TOKEN=…, a fine-grained token limited to commit statuses
# on the repository, root's only). By hand:  systemctl start sejmomat-pr; journalctl -u sejmomat-pr
# One again:  sudo -u sejmomat env SEJMOMAT_STATUS_TOKEN=… /opt/sejmomat-pr/pr-check.sh 64   (or rm its mark in done/)
# Off:     systemctl disable --now sejmomat-pr.timer
# Remove:  also rm -r /opt/sejmomat-pr /var/lib/sejmomat/pr /etc/systemd/system/sejmomat-pr.*
set -eu
here=$(cd "$(dirname "$0")" && pwd)
id sejmomat >/dev/null 2>&1 || { echo "no sejmomat user: see site-setup.sh"; exit 1; }
[ -f /etc/sejmomat-github-status.env ] || { echo "no /etc/sejmomat-github-status.env"; exit 1; }

# what the build and checks.sh need beyond site-setup.sh's packages: Chrome for the pages, curl for the API
apt-get install -y -q --no-install-recommends chromium curl python3-venv git nodejs npm fonts-noto-core \
  poppler-utils tesseract-ocr tesseract-ocr-pol
install -d /opt/sejmomat-pr /opt/sejmomat-pr/pp
npm install -q --prefix /opt/sejmomat-pr/pp --no-audit --no-fund puppeteer-core@23 >/dev/null
install -m 755 "$here/pr-check.sh" "$here/checks.sh" /opt/sejmomat-pr/
install -d -o sejmomat -g sejmomat /var/lib/sejmomat/pr
install -m 644 "$here/sejmomat-pr.service" "$here/sejmomat-pr.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now sejmomat-pr.timer
echo "sejmomat-pr.timer on: journalctl -u sejmomat-pr; logs in /var/lib/sejmomat/pr/logs"
