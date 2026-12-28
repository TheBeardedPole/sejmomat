"""The amendments list's rows (sejmomat/amend_list.py): what a row holds, how the summary counts it, the bills' short
names (data/ai/bill_titles.json: only cuts of the agenda titles) and the fallback cut."""
import json
import re

from sejmomat import amend_list, changes


def vote(n, *, kind="amendment", senate=False, yes=200, no=100, abstain=5, absent=10, need=106, outcome="adopted", rec="przyjąć",
         clubs=("KO",), agenda="Sprawozdanie Komisji o rządowym projekcie ustawy o zmianie ustawy o X", text="w art. 40 wyrazy „12 miesięcy” zastąpić wyrazami „9 miesięcy”"):
    return {
        "sitting": 72, "votingNumber": n, "date": f"2026-12-18T10:{n:02d}:00", "agenda": agenda, "bill": "3440", "senate": senate,
        "yes": yes, "no": no, "abstain": abstain, "notParticipating": absent, "majorityVotes": need, "majorityType": "SIMPLE_MAJORITY",
        "outcome_class": outcome, "against_rec": (rec == "przyjąć") != (outcome == "adopted"),
        "proposer": {"clubs": set(clubs), "mps": []},
        "amendments": [{"kind": kind, "number": 22, "source": "3440-A", "item": {"text": text, "recommendation": rec, "bill_diff": None}}],
    }


def test_row_keys_and_counts():
    bills, rows = amend_list.build([vote(1), vote(2, outcome="rejected", rec="przyjąć", clubs=("PiS", "KO"))], {"3440": {}}, {"3440-A"})
    assert len(bills) == 1 and bills[0]["u"] == 1 and bills[0]["p"] == "3440"
    newest, older = rows
    assert (newest["s"], newest["n"], newest["d"]) == (72, 2, "2026-12-18") and older["n"] == 1
    assert newest["c"] == ["KO", "PiS"], "clubs in the site's fixed order"
    assert newest["o"] == 0 and newest["w"] == 1 and newest["r"] == 1
    assert older["o"] == 1 and "w" not in older
    assert older["p"] == "art. 40" and older["u"] == "3440-A#poprawka-22"
    assert older["b"] == [["replace", "w art. 40", "12 miesięcy", "9 miesięcy"]]
    assert older["mg"] == 100   # simple majority: 200 for against 100 against


def test_senate_and_minority_kinds_and_multi():
    v = vote(3, kind="senate", senate=True)
    v["amendments"].append(dict(v["amendments"][0], number=23))
    m = vote(4, kind="minority")
    _, rows = amend_list.build([v, m], {}, set())
    by = {r["n"]: r for r in rows}
    assert by[3]["k"] == "s" and by[3]["m"] == 2
    assert by[4]["k"] == "m" and "m" not in by[4]
    assert "u" not in by[3], "no link to a print that has no page"


def test_recommendation_only_when_the_items_agree():
    v = vote(5)
    v["amendments"].append({"kind": "amendment", "number": 2, "source": "3440-A", "item": {"text": "x", "recommendation": "odrzucić"}})
    assert amend_list.recommendation(v) == 0
    assert amend_list.recommendation(vote(6, rec="odrzucić")) == 2


def test_figures_count_from_rows():
    _, rows = amend_list.build([vote(1), vote(2, outcome="rejected", rec="odrzucić"), vote(3, outcome="rejected", rec="przyjąć"),
                                vote(4, rec="odrzucić")], {}, set())
    pending = [{"items": [1, 2, 3], "on_agenda": True}, {"items": [1], "on_agenda": False}]
    f = amend_list.figures(rows, pending)
    assert f["total"] == {"n": 4, "adopted": 2}
    assert f["by_rec"]["accept"] == {"n": 2, "adopted": 1} and f["by_rec"]["reject"] == {"n": 2, "adopted": 1}
    assert f["against"] == {"n": 2, "adopted_despite_reject": 1, "rejected_despite_accept": 1}
    assert f["pending"] == {"n": 4, "on_agenda": 3}
    assert f["by_sitting"][0]["n"] == 4 and f["top_sitting"]["sitting"] == 72


def test_changes_pieces_keep_extract():
    t = "w art. 3 wyrazy „a” zastąpić wyrazami „b”; skreślić wyraz „c”; po wyrazie „d” dodać wyraz „e”"
    assert [p[1] for p in changes.pieces(t)] == ["replace", "delete", "insert"]
    assert len(changes.extract(t)) == 3


def test_fallback_title():
    assert amend_list.fallback_title("Sprawozdanie Komisji o rządowym projekcie ustawy o zmianie ustawy o prawie wodnym") == "Zmiana ustawy o prawie wodnym"
    t = amend_list.fallback_title("Sprawozdanie Komisji o uchwale Senatu w sprawie ustawy o ochronie zwierząt")
    assert t == "Ustawa o ochronie zwierząt (poprawki Senatu)"
    assert len(amend_list.fallback_title("Sprawozdanie Komisji o rządowym projekcie ustawy " + "bardzo długi tytuł " * 20)) <= amend_list.TITLE_CUT + 1


def test_short_names_only_cut_the_title():
    """A short name is the model's cut of its agenda title, no longer than the limit, and brings no abbreviation the
    title does not have (the model was told not to; some did)."""
    titles = json.loads(amend_list.TITLES_FILE.read_text(encoding="utf-8"))
    assert len(titles) > 400
    abbr = re.compile(r"\b[A-ZĄĆĘŁŃÓŚŹŻ]{2,}\b")
    for key, short in titles.items():
        assert key == amend_list.agenda_key(key)
        assert 5 <= len(short) <= amend_list.TITLE_CUT, short
        assert not short.endswith(".") or short.endswith(" r."), short
        assert set(abbr.findall(short)) <= set(abbr.findall(key)), (short, key)
