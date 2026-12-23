#!/bin/sh
# Sets up the database's backups (tools/vps/backup.sh, nightly, to the hosting account) and their weekly test
# (tools/vps/restore-test.sh) on the stream's VPS, beside site-setup.sh's user, key and /etc/sejmomat-site.env, which
# must exist. As root, from a checkout or a copy of this folder; safe while the stream is on air, and again to update:
#   sh tools/vps/backup-setup.sh
# By hand:  systemctl start sejmomat-backup (or sejmomat-restore-test); journalctl -u sejmomat-backup
# Off:      systemctl disable --now sejmomat-backup.timer sejmomat-restore-test.timer
set -eu
here=$(cd "$(dirname "$0")" && pwd)
id sejmomat >/dev/null 2>&1 || { echo "no sejmomat user: see site-setup.sh"; exit 1; }
[ -f /etc/sejmomat-site.env ] || { echo "no /etc/sejmomat-site.env: see site-setup.sh"; exit 1; }
apt-get install -y -q --no-install-recommends sqlite3 zstd rsync git python3-venv >/dev/null
install -d /opt/sejmomat-backup
install -m 755 "$here/backup.sh" "$here/restore-test.sh" /opt/sejmomat-backup/
for d in backup restore reports; do install -d -o sejmomat -g sejmomat "/var/lib/sejmomat/$d"; done
install -m 644 "$here/sejmomat-backup.service" "$here/sejmomat-backup.timer" "$here/sejmomat-restore-test.service" \
  "$here/sejmomat-restore-test.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now sejmomat-backup.timer sejmomat-restore-test.timer
echo "on: journalctl -u sejmomat-backup -u sejmomat-restore-test; reports in /var/lib/sejmomat/reports"
