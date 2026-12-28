"""What the Sejm changes after we stored it comes at the next fetch: prints' records and files, bills' stages, RCL
numbers, prints once missing (sejmomat/fetch.py, sejmomat/processes.py)."""
import pytest

from sejmomat import database as db, fetch, processes, store
from test_fetch import ANSWERS, both, sejm   # noqa: F401 (fixtures)

OLD = {"number": "12", "title": "Poselski projekt ustawy", "documentDate": "d", "processPrint": ["12"], "attachments": ["12.pdf"]}
NEW = {**OLD, "title": "Rządowy projekt ustawy", "attachments": ["12.pdf", "12-ustawa.docx"], "changeDate": "2026-12-01T10:00:00"}


def answer(monkeypatch, record, pdf=b"%PDF"):
    monkeypatch.setitem(ANSWERS, "prints", [record])
    monkeypatch.setitem(ANSWERS, "prints/12", record)
    monkeypatch.setitem(ANSWERS, "prints/12/12.pdf", pdf)


def test_a_changed_print_is_read_again_once(both, sejm, monkeypatch):
    answer(monkeypatch, NEW)

    def run():
        fetch.fetch_prints()
        assert store.print_meta("12") == NEW and store.print_text("12").startswith("Art. 1. Projekt ustawy")
        assert store.acts_scanned() == ""   # the acts it cites are looked for again
        sejm.clear()
        fetch.fetch_prints()
        assert not [p for p in sejm if p.startswith("prints/12")]
    data, path = both(run)
    import import_json
    assert import_json.check(db.reader(path), data)[1] == []


def test_prints_of_the_coming_agenda_are_fetched(monkeypatch):
    """The government's motion on the border (print 3479) was on sitting 73's agenda, but came only after a vote."""
    from sejmomat import agenda
    monkeypatch.setattr(processes, "load", lambda: {})
    monkeypatch.setattr(agenda, "upcoming", lambda: ({"groups": [{"items": [{"prints": ["3479"]}, {"prints": []}]}]}, []))
    assert fetch._pending_prints([]) == {"3479"}
    monkeypatch.setattr(agenda, "upcoming", lambda: (None, []))
    assert fetch._pending_prints([]) == set()


def test_files_replaced_under_the_same_name(both, sejm, monkeypatch):
    """Only the change date tells. The copy in cache/ is the old one, so it is not used."""
    both(lambda: None)
    answer(monkeypatch, {**OLD, "changeDate": "2026-10-01T10:00:00"})   # before ours was stored
    fetch.fetch_prints()
    assert "prints/12/12.pdf" not in sejm and "changeDate" not in store.print_meta("12")
    for day, text in (("2026-11-01", "pierwszy "), ("2026-12-01", "drugi ")):
        answer(monkeypatch, {**OLD, "changeDate": day + "T10:00:00"})
        monkeypatch.setattr(fetch, "pdf_text", lambda p, text=text: text * 100)
        fetch.fetch_prints()
        assert store.print_text("12") == text * 100 and store.print_meta("12")["changeDate"][:10] == day
        assert "prints/12/12.pdf" in sejm
        sejm.clear()


@pytest.mark.parametrize("pdf", [None, b"%PDF"])
def test_a_good_text_is_not_lost(both, sejm, monkeypatch, pdf):
    """Files that do not come: all stays, tried again next time. A scan with no OCR here: the text stays."""
    both(lambda: None)
    before = store.print_text("12"), store.print_meta("12")
    answer(monkeypatch, {**OLD, "changeDate": "2026-12-01T10:00:00"}, pdf)
    monkeypatch.setattr(fetch, "pdf_text", lambda p: "")
    fetch.fetch_prints()
    assert store.print_text("12") == before[0]
    assert (store.print_meta("12") == before[1]) == (pdf is None)
    sejm.clear()
    fetch.fetch_prints()
    assert ("prints/12/12.pdf" in sejm) == (pdf is None)


def test_a_print_once_missing_is_asked_for_when_listed(both, sejm, monkeypatch):
    both(fetch.fetch_prints)
    assert "20-A" in store.missing_prints() or "9-A" in store.missing_prints()
    late = {**OLD, "number": "9-A", "title": "Dodatkowe sprawozdanie Komisji", "attachments": []}
    monkeypatch.setitem(ANSWERS, "prints", [late])
    monkeypatch.setitem(ANSWERS, "prints/9-A", late)
    fetch.fetch_prints()
    assert store.print_meta("9-A") == late and "9-A" not in store.missing_prints()


def bill(monkeypatch, closed=None, stages=()):
    monkeypatch.setitem(ANSWERS, "processes?limit=1000&offset=0", [
        {"number": "20", "title": "Rządowy projekt", "documentTypeEnum": "BILL", "changeDate": "c", "closureDate": closed}])
    monkeypatch.setitem(ANSWERS, "processes/20", {"stages": [{"stageName": s} for s in stages]} if stages else None)


def test_stages_added_without_a_new_change_date(both, sejm, monkeypatch, capsys):
    both(lambda: None)
    names = lambda: [s["name"] for s in store.document("processes")["20"]["stages"]]
    recent = processes.date.today().isoformat()
    for closed, stages in ((None, "a"), (None, "ab"), (recent, "abc")):
        bill(monkeypatch, closed, stages)
        processes.fetch()
        assert names() == list(stages)
    bill(monkeypatch, recent)   # its record does not come: the stages stay
    processes.fetch()
    assert names() == list("abc") and "1 not fetched" in capsys.readouterr().out
    bill(monkeypatch, "2024-01-01", "abcd")   # the closing date is in the list; long closed, it is not asked for again
    sejm.clear()
    processes.fetch()
    assert "processes/20" not in sejm


def test_an_rcl_number_given_later(both, sejm, monkeypatch):
    both(lambda: None)
    monkeypatch.setitem(ANSWERS, "processes/20", {"title": "x"})
    fetch.fetch_rcl()
    assert store.document("rcl")["20"] is None
    monkeypatch.setitem(ANSWERS, "processes/20", {"rclNum": "UD9"})
    fetch.fetch_rcl()
    assert store.document("rcl")["20"]["num"] == "UD9"
    sejm.clear()
    fetch.fetch_rcl()
    assert "processes/20" not in sejm


def test_a_scan_read_again_keeps_its_text_unless_it_changed(both, sejm, monkeypatch):
    """OCR reads the same scan a little differently each time."""
    both(lambda: None)
    first = "Komisja wnosi: pkt 1 przyjąć " * 30
    store.write_print_text("12", first)
    monkeypatch.setattr(fetch, "pdf_text", lambda p: "")
    monkeypatch.setattr(fetch, "ocr_available", lambda: True)
    for day, read, kept in (("2026-11-01", first.replace("pkt 1", "pkt I", 3), first), ("2026-12-01", "Nowa treść druku " * 50, None)):
        monkeypatch.setattr(fetch, "ocr_pdf_text", lambda p, read=read: read)
        answer(monkeypatch, {**OLD, "changeDate": day + "T10:00:00"})
        fetch.fetch_prints()
        assert store.print_text("12") == (kept or read) and store.print_meta("12")["changeDate"][:10] == day
