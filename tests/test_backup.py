"""The database's backups to the hosting account (tools/vps/backup.sh) and their weekly test (tools/vps/restore-test.sh):
once a day, never on air, the copies kept by the rule, the limit, and failures reported for the Discord bot."""
import os
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
NOW = 1797984000   # 2026-12-23 00:00 UTC
DIR = "domains/sejmomat.pl/backup"


@pytest.fixture
def vps(tmp_path):
    """backup.sh with made-up ssh and rsync (the hosting is the folder `remote`), sqlite3, zstd and pgrep (on air while
    `air` is there)."""
    for d in ("bin", "remote", "state", "reports"):
        (tmp_path / d).mkdir()
    (tmp_path / "db").write_text("the database")

    def program(name, text):
        (tmp_path / "bin" / name).write_text("#!/bin/bash\n" + text)
        (tmp_path / "bin" / name).chmod(0o755)
    program("pgrep", f"[ -e {tmp_path}/air ]")
    program("ssh", f'[ ! -e {tmp_path}/offline ] || exit 255\nwhile [[ "$1" != *@* ]]; do shift; done; shift\n'
                   f'cd {tmp_path}/remote && bash -c "$*"')
    program("rsync", f'[ ! -e {tmp_path}/offline ] || exit 12\nsrc="${{@: -2:1}}"; dst="${{@: -1}}"\n'
                     f'[[ "$src" != *:* ]] || src={tmp_path}/remote/"${{src#*:}}"\n'
                     f'[[ "$dst" != *:* ]] || dst={tmp_path}/remote/"${{dst#*:}}"\ncp "$src" "$dst"')
    program("sqlite3", '[ "$2" = "PRAGMA quick_check" ] && { echo ok; exit; }\n'
                       'out=${2#.backup }; out=${out//\\\'/}; cp "$1" "$out"')
    program("zstd", 'while [ $# -gt 0 ]; do case "$1" in -o) out=$2; shift;; -*) ;; *) src=$1;; esac; shift; done\n'
                    'cp "$src" "$out" && rm "$src"')

    def run(mode="auto", now=NOW, **env):
        e = {**os.environ, "PATH": f"{tmp_path}/bin:{os.environ['PATH']}", "BACKUP_DB": str(tmp_path / "db"),
             "BACKUP_STATE": str(tmp_path / "state"), "SEJMOMAT_REPORTS": str(tmp_path / "reports"),
             "BACKUP_NOW": str(now), "SSH_HOST": "host", "SSH_USERNAME": "user", **env}
        p = subprocess.run(["bash", ROOT / "tools/vps/backup.sh", mode], env=e, text=True, capture_output=True, timeout=20)
        return p.returncode, p.stdout + p.stderr
    run.path = tmp_path
    run.held = lambda: sorted(p.name for p in (tmp_path / "remote" / DIR).glob("*")) if (tmp_path / "remote" / DIR).exists() else []
    return run


def names(first, last):
    d, out = first, []
    while d <= last:
        out.append(f"sejmomat-{d}.db.zst")
        d += timedelta(days=1)
    return out


def test_the_rule_of_what_is_kept(vps):
    every = names(date(2025, 6, 1), date(2026, 12, 23))
    p = subprocess.run(["bash", ROOT / "tools/vps/backup.sh", "keep"], input="\n".join(every + ["other.txt"]),
                       text=True, capture_output=True)
    kept = sorted(set(every) - set(p.stdout.split()))
    assert kept == [f"sejmomat-2026-{m:02}-01.db.zst" for m in range(1, 13)] + names(date(2026, 12, 17), date(2026, 12, 23))
    assert "other.txt" not in p.stdout


def test_once_a_day_and_old_ones_go(vps):
    (vps.path / "remote" / DIR).mkdir(parents=True)
    for n in names(date(2026, 12, 1), date(2026, 12, 22)):
        (vps.path / "remote" / DIR / n).write_text("old")
    code, out = vps()
    assert code == 0 and "sending sejmomat-2026-12-23.db.zst" in out
    assert vps.held() == ["sejmomat-2026-12-01.db.zst"] + names(date(2026, 12, 17), date(2026, 12, 23))
    assert (vps.path / "remote" / DIR / "sejmomat-2026-12-23.db.zst").read_text() == "the database"
    assert vps() == (0, "")                                    # done for today
    assert "sending sejmomat-2026-12-24" in vps(now=NOW + 86400)[1]


def test_the_stream_comes_first(vps):
    (vps.path / "air").touch()
    assert vps() == (0, "") and vps.held() == []
    assert "on air" in vps("now")[1]


def test_a_failure_is_reported_and_tried_again_later(vps):
    (vps.path / "offline").touch()
    code, out = vps()
    assert code == 1 and "could not be reached" in out
    assert "nie udała" in (vps.path / "reports" / "backup-2026-12-23.txt").read_text()
    assert vps(now=NOW + 3600) == (0, "")                      # not again within three hours
    (vps.path / "offline").unlink()
    assert vps(now=NOW + 4 * 3600)[0] == 0 and len(vps.held()) == 1


def test_the_limit(vps):
    (vps.path / "db").write_bytes(b"x" * 2 * 1048576)
    code, out = vps(BACKUP_LIMIT_MB="1")
    assert code == 1 and "over BACKUP_LIMIT_MB" in out and vps.held() == []
    assert vps(BACKUP_LIMIT_MB="3", now=NOW + 4 * 3600)[0] == 0 and vps.held() == ["sejmomat-2026-12-23.db.zst"]


def test_restore_test_reports_a_missing_backup(tmp_path):
    (tmp_path / "bin").mkdir()
    for name, text in (("pgrep", "exit 1"), ("ssh", "exit 0")):
        (tmp_path / "bin" / name).write_text("#!/bin/bash\n" + text)
        (tmp_path / "bin" / name).chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}/bin:{os.environ['PATH']}", "RESTORE_STATE": str(tmp_path / "state"),
           "SEJMOMAT_REPORTS": str(tmp_path / "reports"), "RESTORE_NOW": str(NOW), "SSH_HOST": "h", "SSH_USERNAME": "u"}
    p = subprocess.run(["bash", ROOT / "tools/vps/restore-test.sh"], env=env, text=True, capture_output=True, timeout=20)
    assert p.returncode == 1 and "no backup on the hosting" in p.stdout
    assert "nie udał" in (tmp_path / "reports" / "restore-2026-12-23.txt").read_text()
    p = subprocess.run(["bash", ROOT / "tools/vps/restore-test.sh"], env=env, text=True, capture_output=True, timeout=20)
    assert p.returncode == 0 and p.stdout == ""                # a failure: again the next day
