"""The database's parallel run on the VPS (tools/vps/baza.sh): when it works, that the stream stops it, and how it compares."""
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools.vps import compare_db   # noqa: E402

NOON = int(datetime(2026, 12, 18, 12, tzinfo=timezone.utc).timestamp())
HOUR = 3600


@pytest.fixture
def vps(tmp_path):
    """Runs baza.sh with a made-up pgrep (on air while the file `air` is there) and python, and stamps of given ages."""
    for d in ("bin", "state", "repo/.venv/bin", "repo/sejmomat"):
        (tmp_path / d).mkdir(parents=True)
    def program(path, text):
        (tmp_path / path).write_text("#!/bin/bash\n" + text)
        (tmp_path / path).chmod(0o755)
    program("bin/pgrep", f"[ ! -e {tmp_path}/broken ] || exit 2\n[ -e {tmp_path}/air ]")
    program("bin/git", "[ \"$1\" != rev-parse ] || echo abc")
    program("repo/.venv/bin/python", f'echo "$@" >> {tmp_path}/calls\ncase "$*" in\n*import_json*) touch "$2";;\n'
                                     f'*fetch*) [ ! -e {tmp_path}/down ] || {{ echo "The read operation timed out"; exit 1; }}; sleep "${{SLOW:-0}}"; echo fetched >> {tmp_path}/calls;;\n*compare_db*) echo "1 files the same, 0 differ";;\n*zmiany*) echo "2 added, 1 changed, 0 removed";;\nesac')
    (tmp_path / "repo/requirements.txt").write_text("")
    (tmp_path / "repo/sejmomat/schema.sql").write_text("")
    program("repo/.venv/bin/pip", "exit 0")

    def run(mode, now=NOON, sitting="true", wait=True, **stamps):
        for name, age in stamps.items():
            path = tmp_path / "state" / name.replace("_", "-")
            path.touch()
            os.utime(path, (now - age, now - age))
        env = {**os.environ, "PATH": f"{tmp_path}/bin:{os.environ['PATH']}", "BAZA_REPO": str(tmp_path / "repo"), "BAZA_STATE": str(tmp_path / "state"),
               "BAZA_NOW": str(now), "BAZA_SITTING": sitting, "BAZA_POLL": "0.1", "BAZA_REQUIREMENTS": str(tmp_path / "req"), "SLOW": "0" if wait else "30"}
        p = subprocess.Popen(["bash", ROOT / "tools/vps/baza.sh", mode], env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return p.communicate(timeout=20)[0].strip() if wait else p
    run.path = tmp_path
    run.calls = lambda: (tmp_path / "calls").read_text() if (tmp_path / "calls").exists() else ""
    return run


def test_it_waits_for_the_stream_to_end(vps):
    (vps.path / "air").touch()
    assert vps("due") == "no" and (vps.path / "state/on-air").exists()
    assert vps("auto") == "" and "on air" in vps("now") and vps.calls() == ""
    (vps.path / "air").unlink()
    (vps.path / "broken").touch()
    assert vps("due", on_air=25 * 60, done=24 * HOUR) == "no"       # cannot tell: as if on air
    (vps.path / "broken").unlink()
    assert vps("due", on_air=10 * 60, done=24 * HOUR) == "no"       # perhaps only restarting
    assert vps("due", on_air=25 * 60, done=24 * HOUR) == "stream"
    assert vps("due", on_air=25 * 60, done=5 * 60) == "no"          # once per broadcast
    assert vps("due", on_air=25 * 60, done=24 * HOUR, failed=10 * 60) == "no"
    assert vps("due", on_air=3 * HOUR, done=24 * HOUR, failed=2 * HOUR) == "stream"


def test_once_a_night_around_sittings(vps):
    three = NOON - 9 * HOUR
    assert vps("due", now=three, on_air=20 * HOUR, done=5 * HOUR) == "night"
    assert vps("due", now=three, on_air=20 * HOUR, done=5 * HOUR, sitting="false") == "no"
    assert vps("due", now=three, on_air=20 * HOUR, done=HOUR // 2) == "no"
    assert vps("due", now=NOON, on_air=20 * HOUR, done=15 * HOUR) == "no"


def test_a_run_imports_once_then_only_fetches(vps):
    out = vps("now")
    assert "importing" in out and "1 files the same" in out and (vps.path / "state/done").exists()
    assert "importing" not in vps("now") and vps.calls().count("import_json") == 1 and vps.calls().count("fetched") == 2
    (vps.path / "repo/sejmomat/schema.sql").write_text("new tables")
    assert "importing" in vps("now")


def test_the_stream_going_on_air_stops_it(vps):
    p = vps("now", wait=False)
    end = time.time() + 10
    while "-m sejmomat fetch" not in vps.calls() and time.time() < end:
        time.sleep(0.05)
    (vps.path / "air").touch()
    out = p.communicate(timeout=10)[0]
    assert "stopped, again after it" in out and p.returncode == 0
    assert not (vps.path / "state/done").exists() and "fetched" not in vps.calls()


def test_a_difference_is_marked_only_when_it_stays():
    out = {"a.json": ("different", "x", "h1"), "b.json": ("only in the files", "", "h2"), "c.json": ("only in the database", "", "")}
    first = compare_db.report(out, 5, {})
    assert first[0].startswith("5 files the same, 3 differ, 0 of them") and not any("LOOK" in line for line in first)
    second = compare_db.report(out, 5, {"a.json": "h1", "b.json": "older"})
    assert [line.split()[2] for line in second if "LOOK" in line] == ["a.json:"]


def test_what_differs():
    f = compare_db.what_differs
    assert f("x.json", '{"1": 1, "2": 2}', '{"1": 1, "2": 3}') == "1 of 2 entries: 2"
    assert f("x.json", '{"v": [1, 2]}', '{"v": [1]}') == "v: 2 in the file, 1 in the database; 1 only in the file, 0 only in the database"
    assert f("x.json", '[1, 2]', '[2, 1]') == "only the order"
    assert f("x.txt", "abc", "ab") == "3 characters in the file, 2 in the database"


def test_a_failed_fetch_keeps_its_log(vps):
    (vps.path / "down").touch()
    out = vps("now")
    assert "The read operation timed out" in out and "kept as failed-" in out
    kept = list((vps.path / "state").glob("failed-*-fetch.log"))
    assert len(kept) == 1 and "timed out" in kept[0].read_text()
    assert kept[0].name in (vps.path / "state/history.log").read_text()


def test_what_the_fetch_changed_is_reported(vps):
    out = vps("now")
    assert "[baza] changed: 2 added, 1 changed, 0 removed" in out
    assert (vps.path / "state/changes.txt").read_text().startswith("2 added")
    assert "fetched: 2 added, 1 changed, 0 removed" in (vps.path / "state/history.log").read_text()
