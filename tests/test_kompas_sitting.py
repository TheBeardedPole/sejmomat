"""The choice of a sitting's Kompas questions (tools/kompas_sitting.py): contested votes, the amendments that fill the
set, and the direction of a Senate amendment's ballots. Votes made up here, in the API's form; no model is asked."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("kompas_sitting", Path(__file__).resolve().parents[1] / "tools" / "kompas_sitting.py")
ks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ks)


def vote(number, bill="100", yes=200, no=200, abstain=0, kind="final", amendment=None, line="yes"):
    return {"sitting": 80, "votingNumber": number, "bill": bill, "title": f"rządowy projekt ustawy o lasach {bill}", "topic": "",
            "motion": None if amendment else [kind, ""], "totals": {"yes": yes, "no": no, "abstain": abstain, "absent": 0},
            "amendments": [{"kind": amendment, "number": number, "text": "w art. 1 skreślić ust. 2"}] if amendment else [],
            "clubs": {"KO": {"line": line}}}


def test_abstentions_make_a_vote_contested():
    assert ks.contested(vote(1, yes=238, no=22, abstain=168))
    assert not ks.contested(vote(1, yes=417, no=2, abstain=6))


def test_one_question_per_bill_the_decision_before_a_rejection():
    laws = ks.choose_laws([vote(1, kind="reject_bill"), vote(2), vote(3, bill="200", kind="reject_bill"), vote(4, bill="300")], {"300"})
    assert [v["votingNumber"] for v in laws] == [2, 3]


def test_pick_leaves_out_technical_and_like_amendments():
    cands = [vote(n, amendment="amendment") for n in range(1, 6)]
    weights = {"80-1": (0, ""), "80-2": (1, ""), "80-3": (3, "definicja"), "80-4": (2, "definicja"), "80-5": (2, "")}
    assert [ks.vid(v) for v in ks.pick(cands, weights, 30, 0)] == ["80-3", "80-5", "80-2"]
    # a thin sitting: a second of a group is asked after all, a technical one never
    assert [ks.vid(v) for v in ks.pick(cands, weights, 30, 20)] == ["80-3", "80-5", "80-2", "80-4"]


def test_pick_spreads_over_bills_and_splits():
    cands = [vote(n, bill="100", amendment="amendment") for n in range(1, 21)] + [vote(21, bill="200", amendment="amendment"),
                                                                              vote(22, bill="100", amendment="amendment", line="no")]
    weights = {ks.vid(v): (2, "") for v in cands}
    got = ks.pick(cands, weights, 30, 0)
    assert [v["votingNumber"] for v in got[:3]] == [1, 22, 21]
    assert sum(v["bill"] == "100" for v in got) == ks.PER_BILL


def test_senate_amendment_ballots_are_flipped(monkeypatch):
    raw = {**vote(5, amendment="senate"), "ballots": {"KO": {"yes": [1], "no": [2], "abstain": [3]}}}
    monkeypatch.setattr(ks, "get", lambda path: raw)
    # the Sejm votes on rejecting the Senate's amendment, so "za" there is a "nie" to the question
    assert ks.positions(ks.full(raw), {1, 2, 3}) == {1: "N", 2: "Y", 3: "A"}


def test_amendments_without_text_are_not_candidates():
    v = vote(6, amendment="amendment")
    v["amendments"].append({"kind": "amendment", "number": 7, "text": None})
    assert ks.amendment_text(v) == ""


def test_a_question_left_out_is_replaced(monkeypatch):
    votes = [vote(1)] + [vote(n, amendment="amendment") for n in range(2, 6)]
    by = {v["votingNumber"]: {**v, "ballots": {"KO": {"yes": [1]}}} for v in votes}

    def get(path):
        if path.startswith("dane/kompas"):
            return {"questions": [], "clubs": [{"id": "KO", "name": "KO"}], "mps": [{"i": 1, "n": "Jan Nowak", "c": "KO"}]}
        if path.startswith("api/v1/sittings/"):
            return votes
        return by[int(path.split("/")[-1].split(".")[0])] if path.startswith("api/v1/votes/") else []
    monkeypatch.setattr(ks, "get", get)
    monkeypatch.setattr(ks, "published", lambda n: {})
    monkeypatch.setattr(ks, "TARGET", 3)
    monkeypatch.setattr(ks, "MIN_QUESTIONS", 2)
    monkeypatch.setattr(ks, "weigh", lambda cands: {"80-2": (3, ""), "80-3": (2, ""), "80-4": (1, ""), "80-5": (0, "")})
    monkeypatch.setattr(ks, "word_questions", lambda new, bills, log: {
        ks.vid(v): {"q": "Czy?", "short": "x", "explain": "y"} for v in new if ks.vid(v) != "80-2"})
    monkeypatch.setattr(ks, "reasons", lambda items: ({it["id"]: [] for it in items}, 0))
    for v in by.values():
        v["date"] = "2027-01-01T10:00:00"
    doc = ks.make(80, log=lambda m: None)
    assert [q["id"] for q in doc["questions"]] == ["80-1", "80-3", "80-4"]   # 80-2 failed the check, 80-5 is technical
