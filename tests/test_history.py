"""What the fetch changed (table history, database.keep_history): kept entry by entry, readable as of any moment,
reported per day; the import writes none, an unchanged fetch none either."""
import json

from sejmomat import database as db, fetch, store
from test_fetch import ANSWERS, both, people, sejm, vote   # noqa: F401 (fixtures)


def fetched(both):
    """The fake fetch into a database imported from the files: (its reader, the moment before the fetch)."""
    start = {}
    data, path = both(lambda: start.setdefault("t", store.now()) and fetch.main([]))
    return db.reader(str(path)), start["t"], path


def test_the_import_keeps_no_history(both):
    data, path = both(lambda: None)
    assert db.reader(str(path)).execute("SELECT COUNT(*) FROM history").fetchone()[0] == 0


def test_what_the_fetch_changed_is_kept(both):
    con, t0, _ = fetched(both)
    got = {(k, key, e, what): fields for k, key, e, _, what, fields in db.changes(con, t0, "9999")}
    # vote 1 of sitting 1 was corrected by the Sejm after it was stored: its old version is kept
    assert "ballots" in got[("votings", "1", "1", "changed")]
    assert ("mps", "", "3", "added") in got and got[("mps", "", "1", "changed")] == ["club"]
    assert ("clubs", "", "A", "removed") in got
    # a sitting not held before: one row for all of it
    assert ("votings", "2", "", "added") in got and not [k for k in got if k[:2] == ("votings", "2") and k[2]]

    old = json.loads(db.as_of(con, "votings", "1", "1", t0))
    new = json.loads(db.as_of(con, "votings", "1", "1", "9999"))
    assert old != new and new == json.loads(db.unit_entry(con, "votings", "1", "1"))
    assert db.as_of(con, "votings", "2", "1", t0) is None and db.as_of(con, "votings", "2", "1", "9999") is not None
    assert db.as_of(con, "mps", "", "3", t0) is None


def test_an_unchanged_fetch_keeps_nothing(both, monkeypatch):
    con, t0, path = fetched(both)
    rows = con.execute("SELECT COUNT(*) FROM history").fetchone()[0]
    changed = db.get_meta(con, "changed")
    monkeypatch.setattr(store, "DATABASE", str(path))
    fetch.main([])
    assert con.execute("SELECT COUNT(*) FROM history").fetchone()[0] == rows
    assert db.get_meta(con, "changed") == changed   # nothing changed, so the data's date stays


def test_the_report(both, monkeypatch):
    con, t0, path = fetched(both)
    lines = db.report(con, t0, "9999")
    assert lines[0].endswith("removed") and lines[0].split()[0].isdigit()
    assert any(line.startswith("votings 1: changed 1 (") and "ballots" in line for line in lines)
    assert "votings 2: added whole" in lines
    monkeypatch.setattr(store, "DATABASE", str(path))
    assert store.changes(t0) == lines
    assert db.report(con, "9999", "9999") == ["0 added, 0 changed, 0 removed"]


def test_long_lists_are_kept_entry_by_entry():
    questions = {"interpellations": [{"num": n, "title": f"t{n}"} for n in range(25)], "writtenQuestions": []}
    split = db._split(questions)
    assert "interpellations/7" in split and "writtenQuestions" in split and "interpellations" not in split
    assert set(db._split([{"id": 1}, {"id": 2}])) == {"1", "2"}
    assert set(db._split([{"id": 1}, {"id": 1}])) == {""}   # ids that repeat: kept whole
    calendar = [{"number": 72, "dates": ["2026-12-17"]}, {"number": 0, "dates": ["2027-01-27"]}, {"number": 0, "dates": ["2027-02-10"]}]
    assert set(db._split(calendar)) == {"72", "0/2027-01-27", "0/2027-02-10"}
