#!/bin/sh
# Sets up the site's fetch, build and upload on the stream's VPS (tools/vps/site.sh), next to the stream.
# As root, after tools/vps/setup.sh:
#   sh /opt/sejmomat/tools/vps/site-setup.sh
# Running it again updates the setup. The timer is enabled only once /etc/sejmomat-site.env has the
# Hostinger login and the key below is allowed there (the script says what is missing).
set -eu

apt-get update -q
apt-get install -y -q git rsync poppler-utils tesseract-ocr tesseract-ocr-pol fonts-noto-core fontconfig \
  python3-venv nodejs npm chromium
# puppeteer-core for tools/check_pages.js (tools/vps/checks.sh), shared with pr-setup.sh
install -d /opt/sejmomat-pr/pp
npm install -q --prefix /opt/sejmomat-pr/pp --no-audit --no-fund puppeteer-core@23 >/dev/null

id sejmomat >/dev/null 2>&1 || useradd --system --create-home --home-dir /var/lib/sejmomat --shell /usr/sbin/nologin sejmomat
HOME_DIR=$(getent passwd sejmomat | cut -d: -f6)

# its own checkout: the stream's /opt/sejmomat and the bot's commits are left alone
if [ ! -d /opt/sejmomat-site/.git ]; then
  install -d -o sejmomat -g sejmomat /opt/sejmomat-site
  runuser -u sejmomat -- git clone -q https://github.com/TheBeardedPole/sejmomat.git /opt/sejmomat-site
  runuser -u sejmomat -- git -C /opt/sejmomat-site remote set-url --push origin git@github.com:TheBeardedPole/sejmomat.git
fi
[ -x /opt/sejmomat-site/.venv/bin/python ] || runuser -u sejmomat -- python3 -m venv /opt/sejmomat-site/.venv
install -d -o sejmomat -g sejmomat "$HOME_DIR/site"

# the key for Hostinger (the bot's deploy key, ~/.ssh/sejmomat_deploy, pushes the fetched data to GitHub)
install -d -m 700 -o sejmomat -g sejmomat "$HOME_DIR/.ssh"
[ -f "$HOME_DIR/.ssh/hostinger" ] || runuser -u sejmomat -- ssh-keygen -q -t ed25519 -N "" -C "sejmomat-vps-site" -f "$HOME_DIR/.ssh/hostinger"

if [ ! -f /etc/sejmomat-site.env ]; then
  cat > /etc/sejmomat-site.env <<'EOF'
# Hostinger: hPanel -> Advanced -> SSH Access shows the host, port and username
SSH_HOST=
SSH_PORT=65002
SSH_USERNAME=
SSH_DIR=domains/sejmomat.pl/public_html/
SITE_URL=https://sejmomat.pl/
GA_MEASUREMENT_ID=G-134T088FZ4
EOF
  chmod 640 /etc/sejmomat-site.env
  chgrp sejmomat /etc/sejmomat-site.env
fi

cp /opt/sejmomat-site/tools/vps/sejmomat-site.service /opt/sejmomat-site/tools/vps/sejmomat-site.timer /etc/systemd/system/
systemctl daemon-reload

. /etc/sejmomat-site.env
if [ -z "${SSH_HOST:-}" ] || [ -z "${SSH_USERNAME:-}" ]; then
  echo
  echo "Next:"
  echo "  1. hPanel -> Advanced -> SSH Access -> SSH keys: add this public key:"
  echo "     $(cat "$HOME_DIR/.ssh/hostinger.pub")"
  echo "  2. put the host and username in /etc/sejmomat-site.env and run this script again"
  exit 0
fi
# the host's key, pinned (the same as the workflow's SSH_KNOWN_HOSTS variable): nothing else is accepted
HOST_KEY="ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOL3AIL6gk3doxYXej3cTG7k1ZtE6SyPxEp3cSzGB2GB"
if ! runuser -u sejmomat -- ssh-keygen -F "[$SSH_HOST]:${SSH_PORT:-65002}" -f "$HOME_DIR/.ssh/known_hosts" >/dev/null 2>&1; then
  echo "[$SSH_HOST]:${SSH_PORT:-65002} $HOST_KEY" | runuser -u sejmomat -- tee -a "$HOME_DIR/.ssh/known_hosts" >/dev/null
fi
if runuser -u sejmomat -- ssh -p "${SSH_PORT:-65002}" -i "$HOME_DIR/.ssh/hostinger" -o BatchMode=yes -o ConnectTimeout=20 \
    "$SSH_USERNAME@$SSH_HOST" true; then
  systemctl enable --now sejmomat-site.timer
  echo "sejmomat-site.timer on: journalctl -u sejmomat-site -f"
else
  echo "Hostinger refused the key: add $HOME_DIR/.ssh/hostinger.pub in hPanel -> SSH Access, then run this again"
fi
