"""The Kompas "dla bezrobotnych" set keeps every question's place (sejmomat/kompas.py long_set, ordered): links number
its questions by place (#k=8…, static/links.js), so a later vote must never move or drop one. Votes made up here, of
the kinds that used to move them: a bill voted on again, a vetoed law coming back as a new bill."""
import json

from sejmomat import kompas


def vote(sitting, number, date, title, kind="final", bill=None):
    return {"sitting": sitting, "votingNumber": number, "date": date, "title": title, "topic": "",
            "motion": (kind, None), "bill": bill}


def whole(sitting, number, date, bill, law):
    return vote(sitting, number, date, f"Pkt. 1 Głosowanie nad całością projektu ustawy {law} (druk nr {bill})", bill=bill)


def places(votes, frozen):
    by_id = {(v["sitting"], v["votingNumber"]): v for v in votes}
    bills = {v["bill"]: {"title": f"Rządowy projekt ustawy {law}"} for v, law in
             ((v, v["title"].split("projektu ustawy ")[1].split(" (druk")[0]) for v in votes if v.get("bill"))}
    out = kompas.ordered(*kompas.long_set({"by_id": by_id, "bill_by_root": bills}), frozen)
    return [kompas._vid(item[0]) if item else None for _, item in out]


A = whole(1, 1, "2024-01-10", "100", "o lasach")
B = whole(1, 2, "2024-01-10", "200", "o drogach")
FROZEN = ["1-1", "1-2"]


def test_published_order_kept():
    assert places([A, B], FROZEN) == ["1-1", "1-2"]


def test_a_bill_voted_again_keeps_its_place():
    again = whole(3, 5, "2024-03-01", "100", "o lasach")
    # the question asks the latest vote, where the first one stood
    assert places([A, B, again], FROZEN) == ["3-5", "1-2"]


def test_new_questions_come_at_the_end():
    c = whole(2, 1, "2024-02-01", "300", "o rzekach")
    d = whole(3, 1, "2024-03-01", "400", "o górach")
    assert places([A, B, c, d], FROZEN) == ["1-1", "1-2", "2-1", "3-1"]
    # and a vote again on a bill past the frozen order keeps that place too
    assert places([A, B, c, d, whole(4, 1, "2024-04-01", "300", "o rzekach")], FROZEN) == ["1-1", "1-2", "4-1", "3-1"]


def test_a_veto_overridden_later_keeps_an_empty_place():
    veto = vote(2, 3, "2024-02-15", "Pkt. 2 Wniosek o ponowne rozpatrzenie ustawy z dnia 10 stycznia 2024 r. o lasach "
                "(druk nr 150) – głosowanie nad przyjęciem", kind="veto")
    c = whole(3, 1, "2024-03-01", "300", "o rzekach")
    assert places([A, B, veto, c], FROZEN) == ["1-1", "1-2", "2-3", "3-1"]
    # the law comes back as a new bill and is passed: its new vote stands for it, the veto's place stays, empty
    back = whole(4, 1, "2024-04-01", "180", "o lasach")
    assert places([A, B, veto, c, back], FROZEN) == ["1-1", "1-2", None, "3-1", "4-1"]


def test_frozen_place_whose_question_is_gone_stays_empty():
    assert places([B], FROZEN) == [None, "1-2"]


def test_the_frozen_order_is_the_published_one():
    """data/kompas_long_order.json is never edited: 1,082 places, each a vote id, none twice."""
    ids = json.loads((kompas.DATA / "kompas_long_order.json").read_text(encoding="utf-8"))["ids"]
    assert len(ids) == 1082 == len(set(ids))
    assert ids[:3] == ["1-35", "1-40", "1-89"] and ids[-1] == kompas.frozen_order()[-1]
