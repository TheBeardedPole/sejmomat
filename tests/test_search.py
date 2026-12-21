"""Full-text search (sejmomat/search.py): word forms joined, the index kept in step with the texts."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import import_json   # noqa: E402
from sejmomat import database as db, search, store   # noqa: E402
from test_database import files, write   # noqa: E402

pytest.importorskip("morfeusz2")


def test_word_forms():
    assert search.forms("Szpitalach") == ("szpital",) and "rolnik" in search.forms("rolnicy")
    assert search.forms("Zandbergowi") == ("zandbergowi",) or "zandberg" in search.forms("Zandbergowi")
    assert search.words("O szpitalach, 3308!") .split()[-1] == "3308"
    assert search.match('szpitale ochron*') == '("szpital") AND "ochron"*'
    with pytest.raises(ValueError):
        search.match("  ,. ")


def test_snippet():
    text = " ".join(["słowo"] * 30) + " o szpitalach powiatowych " + " ".join(["dalej"] * 30)
    got = search.snippet(text, "szpital")
    assert got.startswith("…") and got.endswith("…") and "o «szpitalach» powiatowych" in got
    assert search.snippet("krótko", "szpital") == "krótko…"


@pytest.fixture
def database(tmp_path, monkeypatch):
    data = write(tmp_path / "data", files())
    assert import_json.main([str(tmp_path / "s.db"), "--data", str(data)]) == 0
    monkeypatch.setattr(store, "DATA", data)
    monkeypatch.setattr(store, "DATABASE", str(tmp_path / "s.db"))
    return tmp_path / "s.db"


def test_found_and_kept_in_step(database):
    assert store.search_count("dzień") == 2 and store.search_count("dobry", mp=1) == 1
    assert [r["text"][:5] for r in store.search("dobry", until="2024-01-01")] and store.search_count("dobry", since="2025-01-01") == 0
    day = store.speech_day("2024-01-01", 2)
    day["statements"][0]["text"] = "Szpitale powiatowe"
    store.write_speech_day(day)
    store.write_print_text("12", "Ustawa o szpitalach")
    assert store.search_count("szpital") == 1 and store.search_count("dzień") == 1
    assert [r["number"] for r in store.search("szpital", prints=True)] == ["12"] and store.search_count("koniec", prints=True) == 0
    con = db.reader(database)
    assert import_json.check(con, Path(store.DATA))[1] != []   # the files were not changed: the check says so
    assert [db.search_count(con, '"szpital"', k) for k in ("speech", "print")] == [1, 1]


def test_a_missing_index_row_is_found_by_the_check(database):
    con = db.writer(database)
    with db.transaction(con):
        con.execute("DELETE FROM speech_search WHERE rowid = (SELECT MIN(rowid) FROM speech)")
    assert any("speech_search" in p for p in import_json.check(con, Path(store.DATA))[1])


def test_files_alone_cannot_search(monkeypatch):
    monkeypatch.setattr(store, "DATABASE", "")
    with pytest.raises(RuntimeError):
        store.search("szpital")
