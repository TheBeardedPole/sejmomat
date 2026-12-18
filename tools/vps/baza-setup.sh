#!/bin/sh
# Sets up the database's parallel run (tools/vps/baza.sh) on the stream's VPS, beside site-setup.sh's checkout and user,
# which must exist. As root, from a checkout or a copy of this folder; safe while the stream is on air, and again to update:
#   sh tools/vps/baza-setup.sh
# Off:     systemctl disable --now sejmomat-baza.timer
# Remove:  also rm -r /opt/sejmomat-baza /var/lib/sejmomat/baza /etc/systemd/system/sejmomat-baza.*
set -eu
here=$(cd "$(dirname "$0")" && pwd)
[ -x /opt/sejmomat-site/.venv/bin/python ] || { echo "no /opt/sejmomat-site: see site-setup.sh"; exit 1; }
if systemctl is-enabled -q sejmomat-site.timer 2>/dev/null; then
  echo "sejmomat-site.timer is on: it resets the same checkout; turn one of them off"; exit 1
fi
install -d /opt/sejmomat-baza
install -m 755 "$here/baza.sh" /opt/sejmomat-baza/
install -m 644 "$here/compare_db.py" /opt/sejmomat-baza/
install -d -o sejmomat -g sejmomat /var/lib/sejmomat/baza
install -m 644 "$here/sejmomat-baza.service" "$here/sejmomat-baza.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now sejmomat-baza.timer
echo "sejmomat-baza.timer on: cat /var/lib/sejmomat/baza/last.txt, journalctl -u sejmomat-baza"
