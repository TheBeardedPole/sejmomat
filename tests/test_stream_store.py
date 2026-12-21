"""The stream reads the Sejm's data through sejmomat/store.py: the same from the files and from the database."""
import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import import_json   # noqa: E402
import live_ai   # noqa: E402
import livestream   # noqa: E402
from sejmomat import store   # noqa: E402
from test_database import files, write   # noqa: E402


@pytest.fixture
def both(tmp_path, monkeypatch):
    content = files()
    content["votings/1.json"]["votings"][0]["date"] = "2024-01-01T10:00:00"
    content["proceedings.json"][0]["dates"] = ["2024-01-01", "2024-01-02"]
    data = write(tmp_path / "data", content)
    assert import_json.main([str(tmp_path / "s.db"), "--data", str(data)]) == 0
    monkeypatch.setattr(store, "DATA", data)

    def read(f):
        monkeypatch.setattr(store, "DATABASE", "")
        a = f()
        monkeypatch.setattr(store, "DATABASE", str(tmp_path / "s.db"))
        return a, f()
    return read


def test_the_same_from_files_and_database(both):
    for f in (lambda: livestream.day_statements("2024-01-01"), lambda: livestream.clubs_on("2024-12-31"),
              livestream.districts, lambda: livestream.sitting_day(0, datetime(2024, 1, 2, 11))):
        a, b = both(f)
        assert a == b and a
    a, _ = both(lambda: livestream.day_statements("2024-01-01"))
    assert [x["text"] for x in a][0] == "inna"   # two sittings on one date: the earlier sitting's first
    s = live_ai.Summaries
    assert both(lambda: (s()._process_prints("12"), s().load() >= 0)) == ((["12"], True), (["12"], True))
