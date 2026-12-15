"""An MP's committees with their dates and votes (build._mp_committee_history), from the replayed motions."""
from sejmomat.build import _mp_committee_history


def test_history():
    v1, v2, v3 = {"sitting": 1, "votingNumber": 5}, {"sitting": 2, "votingNumber": 7}, {"sitting": 3, "votingNumber": 9}
    votes = {(1, 5): v1, (2, 7): v2, (3, 9): v3}
    events = [
        {"date": "2024-01-10", "vote": (1, 5), "committees": [{"code": "FPB", "add": [7], "drop": []},
                                                                {"code": "INF", "add": [7], "drop": []}]},
        {"date": "2024-06-01", "vote": (2, 7), "committees": [{"code": "FPB", "add": [], "drop": [7]}]},
        {"date": "2025-02-01", "vote": (3, 9), "committees": [{"code": "FPB", "add": [7], "drop": []}]},
        {"date": "2025-03-01", "vote": None, "committees": [{"code": "OSZ", "add": [7], "drop": []}]},
    ]
    # as memberships.for_site gives it: FPB left once and joined again; OSZ ended without a motion
    per = {"FPB": {"joined": {7: "2025-02-01"}, "former": [(7, "2024-01-10", "2024-06-01")]},
           "INF": {"joined": {7: "2024-01-10"}, "former": []},
           "OSZ": {"joined": {}, "former": [(7, "2025-03-01", None)]}}
    row = {"mp": {"id": 7}, "committees": [{"code": "FPB", "name": "Finansów", "function": None},
                                           {"code": "INF", "name": "Infrastruktury", "function": "przewodniczący"}]}
    _mp_committee_history(events, per, {7: row}, {"FPB": "Finansów", "INF": "Infrastruktury", "OSZ": "Obrony"}, votes)

    assert [(c["code"], c["since"], c["since_vote"]) for c in row["committees"]] == [
        ("FPB", "2025-02-01", v3), ("INF", "2024-01-10", v1)]
    # the latest end first; one that ended without a motion counts as the latest
    assert [(f["code"], f["from"], f["to"], f["from_vote"], f["to_vote"]) for f in row["former_committees"]] == [
        ("OSZ", "2025-03-01", None, None, None),
        ("FPB", "2024-01-10", "2024-06-01", v1, v2)]
    assert row["former_committees"][0]["name"] == "Obrony"


def test_vote_of_print_reads_the_topic():
    from sejmomat.memberships import _vote_of_print
    by_title = {"title": "Zmiany w składach osobowych komisji sejmowych (druk nr 3263)", "topic": ""}
    by_topic = {"title": "Pkt. 27 Zmiany w składach osobowych komisji sejmowych (druk nr ...)",
                "topic": "głosowanie nad przyjęciem wniosku z druku 3431"}   # vote 70-88
    assert _vote_of_print([by_title, by_topic]) == {"3263": by_title, "3431": by_topic}
