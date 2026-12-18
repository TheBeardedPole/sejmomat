"""One fetch into the files and one into the database leave the same data (sejmomat/store.py), on a made-up Sejm API."""
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import import_json   # noqa: E402
from sejmomat import api, committees, database as db, fetch, speeches, store, vetoes   # noqa: E402
from test_database import files, write   # noqa: E402

TITLE = "Pkt. 1 Sprawozdanie Komisji o projekcie ustawy (druki nr 12 i 20)"
ACT = "o zmianie ustawy z dnia 1 stycznia 2020 r. o lasach (Dz. U. z 2026 r. poz. 7)"


def people():
    from test_database import mp
    return [{**mp(2, "KO"), "nowe pole": 1}, mp(1, "NOWY"), mp(3, "KO")]   # a new MP, a new club, a field we do not keep


def vote(n, choice):
    return {"votingNumber": n, "date": "2024-03-01T10:00:00", "sittingDay": 1, "kind": "ELECTRONIC", "title": TITLE,
            "topic": "głosowanie nad całością", "majorityType": "SIMPLE_MAJORITY", "majorityVotes": 1, "yes": 2, "no": 1,
            "abstain": 0, "notParticipating": 0, "totalVoted": 3,
            "votes": [{"MP": 3, "club": "KO", "vote": choice}, {"MP": 2, "club": "KO", "vote": "YES"}, {"MP": 1, "club": "NOWY", "vote": "NO"}]}


ANSWERS = {
    "proceedings": [{"number": 1, "title": "1.", "dates": ["2024-01-01"], "current": False},
                    {"number": 2, "title": "2.", "dates": ["2024-03-01"], "current": True},
                    {"number": 0, "title": "Planowane", "dates": ["2099-01-01"], "current": False}],
    "proceedings/1": {"agenda": "<ol><li>a</li></ol>"}, "proceedings/2": {"agenda": "<ol><li>b</li></ol>", "schedule": "10:00"},
    "MP": people(), "clubs": [{"id": "KO", "name": "Koalicja"}, {"id": "NOWY", "name": "Nowy"}],
    "committees": [{"code": "ZDR", "name": "Zdrowia", "type": "STANDING", "members": [{"id": 3, "function": "przewodniczący"}]}],
    "committees/ZDR/sittings": [{"num": n, "date": "2024-01-02", "status": "FINISHED", "agenda": '<div class="agenda-indent-0">Druk nr 12</div>'} for n in (2, 1)],
    "processes?limit=5000": [{"number": "20", "title": "Rządowy projekt"}], "processes/20": {"rclNum": "UD2", "rclLink": "https://r", "stages": [
        {"stageName": "III czytanie", "date": "2024-03-01", "textAfter3": "https://api.sejm.gov.pl/sejm/term10/prints/20/ustawa.pdf"}]},
    "processes?limit=1000&offset=0": [{"number": "20", "title": "Rządowy projekt", "documentTypeEnum": "BILL", "changeDate": "c"}],
    "bills?limit=5000": [{"publicConsultation": True, "print": "20", "number": "K2", "publicConsultationStartDate": "a"}],
    "interpellations?limit=500&offset=0&sort_by=num": [{"num": 8, "title": "x", "from": ["3"], "to": ["minister"], "replies": [{"from": "Jan"}]}],
    "votings": [{"proceeding": 1}, {"proceeding": 2}],
    "votings/1": [{"votingNumber": 1}], "votings/1/1": vote(1, "NO"),   # corrected after it was stored
    "votings/2": [{"votingNumber": 2}, {"votingNumber": 1}], "votings/2/1": vote(1, "ABSTAIN"), "votings/2/2": vote(2, "ABSENT"),
    "prints": [], "prints?limit=10000": [],
    "prints/20": {"number": "20", "title": "Uchwała Senatu w sprawie ustawy " + ACT, "documentDate": "d", "processPrint": ["20"], "attachments": ["20.pdf"], "inne": 1},
    "prints/20/20.pdf": b"%PDF", "prints/20/ustawa.pdf": b"%PDF",
    "videos/2024-03-01": [{"type": "posiedzenie", "videoLink": "https://v?x", "startDateTime": "s"}],
    "proceedings/2/2024-03-01/transcripts": {"statements": [{"num": 0}, {"num": 1, "memberID": 3, "name": "Ż"}, {"num": 2, "name": "Minister"}]},
    "proceedings/2/2024-03-01/transcripts/1": '<h2 class="punkt">1. punkt porządku dziennego:</h2><p class="punkt-tytul">Ustawa (druk nr 12)</p><h2 class="mowca">Ż</h2><p>Dzień dobry</p>',
    "proceedings/2/2024-03-01/transcripts/2": "",
    "acts/DU/2026/7": {"ELI": "DU/2026/7", "title": "Lasy", "textPDF": True, "references": {}}, "acts/DU/2026/7/text.pdf": b"%PDF",
}


@pytest.fixture
def sejm(monkeypatch, tmp_path):
    lock, asked = threading.Lock(), []

    def get(path, *, binary=False, text=False, retries=5, base=api.BASE):
        with lock:
            asked.append(path)
        return json.loads(json.dumps(got)) if not isinstance(got := ANSWERS.get(path), bytes) else got
    monkeypatch.setattr(api, "get", get)
    monkeypatch.setattr(committees, "_has_transcript", lambda code, num: num == 1)
    monkeypatch.setattr(fetch, "pdf_text", lambda p: f"Art. 1. Projekt ustawy {ACT}\n" * 20)
    monkeypatch.setattr(fetch, "ocr_available", lambda: False)
    monkeypatch.setattr(vetoes, "ocr_available", lambda: False)
    monkeypatch.setattr(fetch, "CACHE", tmp_path / "cache")
    return asked


@pytest.fixture
def both(monkeypatch, tmp_path, sejm):
    """Runs a function on the files, then on a database made from the same start."""
    content = files()
    content["prints/12.json"]["title"] = "Poselski projekt ustawy"
    content["prints/12.txt"] = "Art. 1. W ustawie z dnia 1 stycznia 2020 r. o lasach (Dz. U. z 2026 r. poz. 7)\n" * 20
    data = write(tmp_path / "data", content)
    assert import_json.main([str(tmp_path / "s.db"), "--data", str(data)]) == 0
    monkeypatch.setattr(store, "DATA", data)
    monkeypatch.setattr(store, "ACTS", data / "acts")

    def run(f):
        monkeypatch.setattr(store, "DATABASE", "")
        f()
        monkeypatch.setattr(store, "DATABASE", str(tmp_path / "s.db"))
        f()
        return data, tmp_path / "s.db"
    return run


def test_the_same_fetch_leaves_the_same_data(both, sejm, capsys):
    data, path = both(fetch.run)
    out = capsys.readouterr().out
    assert "not updated" not in out and "not fetched" not in out, out
    assert import_json.check(db.reader(path), data)[1] == []
    assert not list(data.rglob("*.tmp"))
    # and what was there to fetch has arrived
    assert store.sitting_numbers() == [1, 2, 10] and store.speech_dates() == ["2024-01-01", "2024-03-01"]
    assert store.sittings()[0]["votings"][0]["ballots"] == {"KO": {"N": [3], "Y": [2]}, "NOWY": {"N": [1]}}
    assert store.passed_text("20") and "DU/2026/7" in store.act_ids() and "20-A" not in store.print_numbers()


def test_nothing_new_changes_nothing(both, sejm):
    _, path = both(fetch.run)
    con = db.writer(path)
    db.set_meta(con, "changed", "before")
    before = list(db.export(con))
    sejm.clear()
    fetch.run()
    assert db.get_meta(con, "changed") == "before" and list(db.export(con)) == before
    assert not [p for p in sejm if p.startswith("acts/") or p.endswith(".pdf")]   # nothing downloaded twice


def test_a_failed_step_leaves_the_rest(both, monkeypatch, capsys):
    monkeypatch.setitem(ANSWERS, "interpellations?limit=500&offset=0&sort_by=num", [{"num": 8, "from": ["99"]}])   # no such MP
    _, path = both(lambda: None)
    before = store.document("questions")
    fetch.run()
    assert "questions: not updated" in capsys.readouterr().out
    assert store.document("questions") == before and 2 in store.sitting_numbers()


def test_a_date_in_two_sittings_keeps_both(both, monkeypatch):
    monkeypatch.setitem(ANSWERS, "proceedings", [{"number": 1, "dates": ["2024-01-31", "2024-02-01"]}, {"number": 2, "dates": ["2024-02-01"]}])
    monkeypatch.setitem(ANSWERS, "proceedings/1/2024-01-31/transcripts", None)
    said = lambda name: {"statements": [{"num": 1, "name": name, "memberID": 0}]}
    monkeypatch.setitem(ANSWERS, "proceedings/1/2024-02-01/transcripts", said("A"))
    monkeypatch.setitem(ANSWERS, "proceedings/2/2024-02-01/transcripts", said("B"))
    monkeypatch.setitem(ANSWERS, "proceedings/1/2024-02-01/transcripts/1", "<p>a</p>")
    monkeypatch.setitem(ANSWERS, "proceedings/2/2024-02-01/transcripts/1", "<p>b</p>")

    def fetched():
        for n in range(1, 6):   # the first is past the days fetched again: only the missing one of it is
            store.write_speech_day({"date": f"2024-02-0{n}", "sitting": 2, "videos": [], "statements": []})
        speeches.fetch()
        days = {s: store.speech_day("2024-02-01", s) for s in (1, 2, 3)}
        assert days[3] is None and [(days[s]["day"], len(days[s]["statements"])) for s in (1, 2)] == [(2, 1), (1, 0)]
    both(fetched)


def test_the_later_sitting_has_the_plain_file_name_in_any_order(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DATA", tmp_path)
    monkeypatch.setattr(store, "DATABASE", None)
    for order in ((46, 47), (47, 46)):
        for s in (*order, *order):
            store.write_speech_day({"date": "2025-12-05", "sitting": s, "statements": []})
        assert {p.name: store._json(p)["sitting"] for p in (tmp_path / "speeches").iterdir()} == {"2025-12-05.json": 47, "2025-12-05-46.json": 46}
        for p in (tmp_path / "speeches").iterdir():
            p.unlink()


def test_the_same_number_at_two_sittings_on_a_date_keeps_both_texts():
    x = {"date": "2025-12-05", "num": 3}
    listing, texts = speeches.split_for_site([{**x, "sitting": 47, "text": "a"}, {**x, "sitting": 46, "text": "b"}])
    assert [texts[i["key"]] for i in listing] == ["a", "b"] and listing[0]["key"] == "2025-12-05#3"
