"""A fetch of part of the term (sejmomat/period.py), the Sejm's own records kept, and a database started by the fetch."""
import pytest

from sejmomat import database as db, fetch, period, store
from test_fetch import ANSWERS, both, people, sejm, vote   # noqa: F401 (fixtures)

CALENDAR = [{"number": 1, "dates": ["2024-01-02", "2024-01-01"]}, {"number": 2, "dates": ["2024-03-01"]},
            {"number": 4, "dates": ["2024-05-01"]}, {"number": 0, "dates": ["2099-01-01"]}, {"number": 5, "dates": ["2099-02-01"]}]


def test_periods():
    p = period.of_sittings(CALENDAR, "1-2, 4")
    assert p.sittings == {1, 2, 4} and p.start == "2024-01-01"
    assert [p.holds(d) for d in ("2024-02-10", "2024-03-01T23:00:00", "2024-03-02", "2024-05-01", None)] == [True, True, False, True, False]
    p = period.of_days(CALENDAR, "2024-01-02", "2024-03-01")
    assert p.sittings == {1, 2} and not p.holds("2024-01-01") and p.holds("2024-03-01T10:00:00")
    assert period.of_days(CALENDAR, until="2024-01-01").sittings == {1}
    p = period.latest(CALENDAR, "2024-05-01", 2)
    assert p.sittings == {2, 4, 5} and p.holds("2099-02-01")   # the next sitting too, as its agenda comes out
    for wrong in ("3", "2-1", "x", "", "1-3"):
        with pytest.raises(ValueError):
            period.of_sittings(CALENDAR, wrong)
    with pytest.raises(ValueError):
        period.of_days(CALENDAR, "2024-03-01", "2024-01-01")


@pytest.mark.parametrize("args", [["--sittings", "1", "--since", "2024-01-01"], ["--only", "votes,cats"], ["--since", "1 May"], ["--sittings", "9"]])
def test_wrong_options_fetch_nothing(args, sejm, monkeypatch):
    monkeypatch.setattr(store, "DATABASE", "")
    with pytest.raises(SystemExit) as e:
        fetch.main(args)
    assert e.value.code == 2 and set(sejm) <= {"proceedings"}


def test_a_period_leaves_the_rest_alone(both, sejm, monkeypatch):
    monkeypatch.setitem(ANSWERS, "committees/ZDR/sittings", [{"num": 1, "date": "2024-01-02", "status": "CANCELLED"}, {"num": 5, "date": "2024-03-01", "status": "PLANNED"}])
    ask = lambda n, day: {"num": n, "title": "nowe", "from": ["3"], "receiptDate": day}
    monkeypatch.setitem(ANSWERS, "interpellations?limit=500&offset=0&sort_by=num", [ask(6, "2024-03-01"), ask(7, "2024-01-01"), ask(8, "2024-03-02")])
    before = {}

    def run():
        before.update(processes=store.document("processes"), ten=store.sittings()[-1])
        fetch.main(["--sittings", "2"])
        assert store.sitting_numbers() == [1, 2, 10] and store.sittings()[-1] == before["ten"]
        meetings = store.document("committee_sittings")
        assert [(m["num"], m["status"]) for m in meetings["ZDR"]] == [(1, "FINISHED"), (2, "FINISHED"), (5, "PLANNED")] and "OLD" in meetings
        assert [(q["num"], q["title"]) for q in store.document("questions")["interpellations"]] == [(6, "nowe"), (7, "W sprawie")]
        assert before["processes"].items() <= store.document("processes").items() and "20" in store.document("processes")
        assert store.speech_dates() == ["2024-01-01", "2024-03-01"]
    data, path = both(run)
    import import_json
    assert import_json.check(db.reader(path), data)[1] == []   # files and database alike
    assert "votings/1" not in sejm


def test_some_kinds_only(both, sejm):
    both(lambda: None)
    fetch.main(["--only", "votes"])
    assert store.sitting_numbers() == [1, 2, 10]
    assert not [p for p in sejm if p.startswith(("prints", "processes", "acts", "videos", "interpellations", "committees/"))]


def test_the_original_records_are_kept(both, sejm, monkeypatch, capsys):
    _, path = both(fetch.run)
    con = db.reader(path)
    assert db.raw(con, "vote", "2/1") == vote(1, "ABSTAIN")
    assert db.raw(con, "mp", 2) == people()[0] and db.raw(con, "mp", 2)["nowe pole"] == 1   # a field we have no column for
    assert db.raw(con, "print", "20")["inne"] == 1 and db.raw(con, "process", "20")["rclNum"] == "UD2"
    assert db.raw(con, "statement", "2/2024-03-01/1") == {"num": 1, "memberID": 3, "name": "Ż"}
    assert db.raw(con, "act", "DU/2026/7") and db.raw(con, "committee_meeting", "ZDR/1") and db.raw(con, "video", "2024-03-01")
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    assert "new fields" not in capsys.readouterr().out   # all are new on the first day: nothing to report

    w = db.writer(path)
    db.set_meta(w, "changed", "before")
    w.execute("UPDATE raw SET changed = 'x'")
    w.execute("UPDATE raw_field SET seen = '2020-01-01T00:00:00+00:00'")
    monkeypatch.setitem(ANSWERS, "MP", [{**m, "x": {"y": [{"z": 1}]}} if m["id"] == 3 else m for m in people()])
    fetch.run()
    out = capsys.readouterr().out
    assert "new fields in the Sejm's records: mp x, mp x.y, mp x.y[].z\n" in out
    assert w.execute("SELECT kind, key FROM raw WHERE changed <> 'x'").fetchall() == [("mp", "3")]
    assert db.get_meta(w, "changed") == "before"   # no change to what the site is built from


def test_data_used_as_keys_is_not_a_field():
    rec = {"votes": [{"MP": 1, "listVotes": {"1": "YES", "2": {"a": 1}}}], "references": {"Akty zmienione": [{"id": "x"}]}}
    assert set(db._fields(rec)) == {"votes", "votes[].MP", "votes[].listVotes", "votes[].listVotes.*.a", "references", "references.*[].id"}


def test_a_period_fills_in_missing_records(both, sejm):
    """Sittings stored before the records were kept: a plain fetch does not go back for them, a period does, once."""
    _, path = both(fetch.run)
    w = db.writer(path)
    db.write_sitting(w, {"sitting": 1, "votings": []})
    store_newest = ANSWERS["votings"]
    try:
        ANSWERS["votings"] = [*store_newest, {"proceeding": 8}, {"proceeding": 9}]
        w.execute("DELETE FROM raw")
        sejm.clear()
        fetch.run()
        assert "votings/1" not in sejm
        fetch.main(["--sittings", "1", "--only", "votes"])
        assert "votings/1" in sejm and db.raw(w, "vote", "1/1") and store.sittings()[0]["votings"]
        sejm.clear()
        fetch.main(["--sittings", "1", "--only", "votes"])
        assert "votings/1" not in sejm
    finally:
        ANSWERS["votings"] = store_newest


def test_a_new_database_starts_with_the_last_sittings(sejm, tmp_path, monkeypatch):
    """It goes on from there, and nothing but the fetch opens it."""
    monkeypatch.setattr(db, "partial_allowed", False)
    monkeypatch.setattr(fetch, "FIRST_SITTINGS", 1)
    path = tmp_path / "new" / "s.db"
    monkeypatch.setattr(store, "DATABASE", str(path))
    fetch.main([])
    assert store.sitting_numbers() == [2] and store.speech_dates() == ["2024-03-01"] and "votings/1" not in sejm
    assert [p.get("agenda") for p in store.document("proceedings")] == [None, "<ol><li>b</li></ol>", None]
    sejm.clear()
    fetch.main([])
    assert store.sitting_numbers() == [2] and "votings/1" not in sejm and "votings/2" in sejm
    fetch.main(["--sittings", "1", "--only", "votes"])
    assert store.sitting_numbers() == [1, 2]
    monkeypatch.setattr(db, "partial_allowed", False)
    db._connections.clear()
    with pytest.raises(db.Incomplete):
        store.sitting_numbers()


def test_a_mistyped_period_starts_no_database(sejm, tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DATABASE", str(tmp_path / "s.db"))
    with pytest.raises(SystemExit):
        fetch.main(["--sittings", "99"])
    assert not (tmp_path / "s.db").exists()
