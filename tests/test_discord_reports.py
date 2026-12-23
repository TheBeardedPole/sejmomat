"""The VPS jobs' reports the Discord bot posts in #bot-log (tools/discord/reports.py): each once, oldest first."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools" / "discord"))
import reports  # noqa: E402


def test_each_report_once_oldest_first(tmp_path):
    for i, name in enumerate(("restore-2026-12-27.txt", "backup-2026-12-23.txt")):
        (tmp_path / name).write_text(f"report {name}\n")
        os.utime(tmp_path / name, (1000 + i, 1000 + i))
    (tmp_path / "long.txt").write_text("x" * 3000)
    os.utime(tmp_path / "long.txt", (2000, 2000))
    (tmp_path / "not-a-report.log").write_text("no")
    got = reports.waiting(tmp_path)
    assert [p.name for p, _ in got] == ["restore-2026-12-27.txt", "backup-2026-12-23.txt", "long.txt"]
    assert got[0][1] == "report restore-2026-12-27.txt" and len(got[2][1]) < 2000
    for p, _ in got:
        reports.sent(p, now=5000)
    assert reports.waiting(tmp_path) == []
    (tmp_path / "backup-2026-12-23.txt").write_text("again")     # the same name the next time: kept apart
    reports.sent(tmp_path / "backup-2026-12-23.txt", now=5000)
    assert sorted(p.name for p in (tmp_path / "sent").iterdir()) == [
        "backup-2026-12-23-5000.txt", "backup-2026-12-23.txt", "long.txt", "restore-2026-12-27.txt"]
    for p in (tmp_path / "sent").iterdir():
        os.utime(p, (5000, 5000))
    (tmp_path / "later.txt").write_text("a month on")
    reports.sent(tmp_path / "later.txt", now=5000 + reports.KEEP_SENT + 1)   # those sent a month before go
    assert [p.name for p in (tmp_path / "sent").iterdir()] == ["later.txt"]


def test_no_folder_yet(tmp_path):
    assert reports.waiting(tmp_path / "none") == []
