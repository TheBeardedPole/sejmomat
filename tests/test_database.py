"""The SQLite database (sejmomat/database.py) and the move into it (tools/import_json.py), on a tiny made-up data/."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import export_json   # noqa: E402
import import_json   # noqa: E402
from sejmomat import database as db, fetch, store   # noqa: E402


def mp(i, club):
    return {"id": i, "firstLastName": f"Żaneta Łoś {i}", "lastName": "Łoś", "club": club, "active": i != 2,
            "districtName": "Toruń", "districtNum": 5, "voivodeship": "kujawsko-pomorskie", "birthDate": "1970-01-01",
            "educationLevel": "wyższe", "profession": None, "numberOfVotes": 10, "oathDate": "2023-11-13",
            "mandateExpiryDate": None, "inactiveCause": None, "waiverDesc": None}


def files():
    process = {"number": "12", "title": "Projekt", "type": "projekt ustawy", "submitted": "2024-01-01", "changed": "x",
               "closed": None, "passed": False, "urgency": "NORMAL", "description": "", "prints": [],
               "stages": [{"date": None, "name": "I czytanie", "decision": "", "committee": "", "depth": 0}]}
    question = {"num": 7, "title": "W sprawie", "from": [2, 1], "to": ["minister zdrowia"], "received": "2024-01-01",
                "sent": None, "late": {"minister zdrowia": 3},
                "replies": [{"date": "2024-02-01", "from": "Jan", "prolongation": True}], "web": "https://x"}
    speech = {"num": 1, "mp": None, "name": "Minister", "function": "Minister", "start": None, "end": None,
              "unspoken": False, "rapporteur": False, "point": "1.", "agenda": ["1. Punkt"], "prints": ["12", "999"],
              "text": "Dzień dobry\n\"cytat\" 🙂"}
    meeting = {"num": 1, "date": "2024-01-02", "start": "a", "end": None, "status": "FINISHED", "closed": False,
               "remote": True, "joint": [], "agenda": [[0, "Sprawy"]], "prints": ["12"], "video": None, "stream": None,
               "transcript": None}
    proceeding = {"number": 0, "title": "Planowane", "dates": ["2026-12-30"], "current": False}
    return {
        "clubs.json": [{"id": "KO", "name": "Koalicja"}, {"id": "A", "name": "Klub A"}],
        "mps.json": [mp(2, "KO"), mp(1, "A")],
        "committees.json": [{"code": "ZDR", "name": "Zdrowia", "type": "STANDING", "members": [{"id": 1, "function": None}, {"id": 2, "function": "przewodniczący"}]},
                            {"code": "ASW", "name": "Administracji", "type": "STANDING", "members": []}],
        "past_terms.json": {"3": [["Jan Kot", "1950-01-01"]], "9": [["Ewa Lis", ""]]},
        "rcl.json": {"12": {"num": "UD1", "link": "https://rcl"}, "5": None},
        "consultations.json": {"12": {"number": "K1", "start": "a", "end": "b", "results": True}},
        "committee_sittings.json": {"ZDR": [meeting, {**meeting, "num": 2}], "OLD": []},
        "processes.json": {"12": process, "3": {**process, "number": "3", "stages": []}},
        "vetoes.json": {"90": {"number": "90", "title": "Weto", "date": "d", "process": "12", "law_date": "l", "law": "u", "pages": 2, "paragraphs": ["a"]}},
        "proceedings.json": [proceeding, {**proceeding, "agenda": "<b>x</b>", "schedule": "y"}],
        "questions.json": {"interpellations": [question], "writtenQuestions": []},
        "votings/1.json": {"sitting": 1, "votings": [
            {"votingNumber": 1, "date": "d", "sittingDay": 1, "kind": "ELECTRONIC", "title": "t", "topic": "o",
             "majorityType": "SIMPLE_MAJORITY", "majorityVotes": 1, "yes": 1, "no": 1, "abstain": 0, "notParticipating": 0,
             "totalVoted": 2, "ballots": {"Dawny": {"Y": [2]}, "KO": {"N": [1]}}}]},
        "votings/10.json": {"sitting": 10, "votings": []},
        "speeches/2024-01-01.json": {"date": "2024-01-01", "sitting": 2, "videos": [], "statements": [speech, {**speech, "num": 2, "mp": 1}], "day": 1},
        "prints/12.json": {"number": "12", "title": "Druk", "documentDate": "d", "processPrint": ["12"], "attachments": ["12.pdf"]},
        "prints/12.txt": "ż" * 10 + "\r\nkoniec\f",
        "prints/12.docx.json": [{"level": None, "text": "a"}, {"level": 1, "text": "b"}],
        "prints/12-A.json": {"number": "12-A", "title": "Druk", "documentDate": "d", "processPrint": [], "attachments": []},
        "prints/_missing.json": ["13-A", "9-A"],
        "passed/12.json": {"process": "12", "url": "https://u"}, "passed/12.txt": "ustawa",
        "acts/DU-2026-1.json": {"ELI": "DU/2026/1", "title": "Ustawa", "type": "Ustawa", "status": "s", "announcementDate": "d", "references": {"Odesłania": [{"id": "x"}]}},
        "acts/DU-2026-1.txt": "Art. 1.", "acts/DU-2026-2.txt": "Art. 2.", "acts/_scanned.txt": "abc\n",
    }


def write(root, content):
    for name, obj in content.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((obj if name.endswith(".txt") else db.dumps(obj)).encode())
    return root


@pytest.fixture
def data(tmp_path):
    return write(tmp_path / "data", files())


def run(data, path):
    return import_json.main([str(path), "--data", str(data)])


@pytest.fixture
def moved(data, tmp_path):
    path = tmp_path / "s.db"
    assert run(data, path) == 0
    return path


def test_everything_comes_back(data, moved, tmp_path):
    export_json.main(moved, tmp_path / "out")
    names = sorted(str(p.relative_to(data)) for p in data.rglob("*") if p.is_file())
    assert names == sorted(str(p.relative_to(tmp_path / "out")) for p in (tmp_path / "out").rglob("*") if p.is_file())
    for n in names:
        if n.startswith("speeches/"):   # "day" comes earlier in the newer files
            assert json.loads((data / n).read_text()) == json.loads((tmp_path / "out" / n).read_text())
        else:
            assert (data / n).read_bytes() == (tmp_path / "out" / n).read_bytes(), n


def test_the_store_reads_the_same_from_both(data, moved, monkeypatch):
    monkeypatch.setattr(store, "DATA", data)
    monkeypatch.setattr(store, "ACTS", data / "acts")

    def everything():
        out = [store.document(n) for n in store.DOCUMENTS] + [store.sittings(), store.speech_days(), store.print_numbers()]
        for n in ("12", "12-A", 12, "404"):
            out += [f(n) for f in (store.print_meta, store.print_text, store.print_size, store.print_docx, store.passed_text, store.passed_meta)]
        for e in ("DU/2026/1", "DU/2026/2", "DU/2026/3"):
            out += [store.act_text(e), store.act_meta(e), store.act_version(e)]
        return out
    monkeypatch.setattr(store, "DATABASE", "")
    from_files = everything()
    monkeypatch.setattr(store, "DATABASE", str(moved))
    from_database = everything()
    # the files are read with \n for every line end, the database as they are
    assert from_files == [x.replace("\r\n", "\n") if isinstance(x, str) else x for x in from_database]


@pytest.mark.parametrize("change", ["field", "mp", "type"])
def test_what_does_not_fit_stops_the_import(data, tmp_path, change):
    content = files()
    if change == "field":
        content["prints/12.json"]["nowe"] = 1
    elif change == "mp":
        content["votings/1.json"]["votings"][0]["ballots"]["KO"]["N"] = [77]   # no such MP
    else:
        content["mps.json"][0]["active"] = "tak"
    write(data, content)
    with pytest.raises((db.Unknown, db.sqlite3.IntegrityError)):
        run(data, tmp_path / "s.db")
    assert not (tmp_path / "s.db").exists()


def test_a_file_left_behind_is_a_problem(data, tmp_path, capsys):
    write(data, {"votings/extra.txt": "x"})
    assert run(data, tmp_path / "s.db") == 1
    assert "votings/extra.txt: not in the database" in capsys.readouterr().out
    assert not (tmp_path / "s.db").exists()


def test_check_finds_a_difference(data, moved, capsys):
    assert import_json.main([str(moved), "--check", "--data", str(data)]) == 0
    write(data, {"prints/12.txt": "inny tekst"})
    assert import_json.main([str(moved), "--check", "--data", str(data)]) == 1
    assert "prints/12.txt: reads back differently" in capsys.readouterr().out


def test_an_unfinished_or_missing_database_is_refused(tmp_path):
    db.create(tmp_path / "empty.db").close()
    for name in ("empty.db", "none.db"):
        with pytest.raises(db.Incomplete):
            db.reader(tmp_path / name)
    assert not (tmp_path / "none.db").exists()


def test_fetch_does_not_mix_the_two(monkeypatch):
    monkeypatch.setattr(store, "DATABASE", "s.db")
    with pytest.raises(SystemExit):
        fetch.run()


def test_an_existing_database_is_not_overwritten(data, moved):
    with pytest.raises(SystemExit):
        run(data, moved)


def test_writing_again_replaces_and_a_failure_changes_nothing(moved):
    con = db.writer(moved)
    before = list(db.export(con))
    with db.transaction(con):
        for name in db.DOCUMENTS:
            db.write_document(con, name, db.document(con, name))
        for s in db.sittings(con):
            db.write_sitting(con, s)
        for d in db.speech_days(con):
            db.write_speech_day(con, d)
    assert list(db.export(con)) == before
    with pytest.raises(db.sqlite3.IntegrityError), db.transaction(con):
        db.write_document(con, "mps", [mp(1, "A")])   # MP 2 has ballots and questions
    assert list(db.export(con)) == before
    with db.transaction(con):
        db.write_document(con, "clubs", [{"id": "A", "name": "Klub A"}])   # KO ended, its ballots stay
    assert db.document(con, "clubs") == [{"id": "A", "name": "Klub A"}]
    assert db.sittings(con)[0]["votings"][0]["ballots"] == {"Dawny": {"Y": [2]}, "KO": {"N": [1]}}
    con.close()
