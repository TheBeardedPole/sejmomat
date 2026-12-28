"""The files behind the search on an MP's page (sejmomat/profiles.py versus_files, search_files; static/mpsearch.js)
on a few made-up votes: the list's substantive flag and prints, each MP's letters, and the club then with its line."""
from sejmomat import profiles


def vote(sitting, number, day, topic, ballots, lines, passed=True, title=None):
    clubs = {club: {"Y": 0, "N": 0, "A": 0, "line": lines.get(club)} for club in ballots}
    for club, groups in ballots.items():
        for code, ids in groups.items():
            if code in "YNA":
                clubs[club][code] = len(ids)
    return {"sitting": sitting, "votingNumber": number, "date": f"{day}T10:00:00", "topic": topic,
            "title": title or topic, "agenda": "Pkt. 1", "senate": False, "outcome_class": "adopted" if passed else "rejected",
            "ballots": ballots, "clubs": clubs}


VOTES = [
    vote(1, 1, "2026-01-10", "Głosowanie nad całością projektu ustawy (druk nr 101)",
         {"KO": {"Y": [1, 2], "N": [3]}, "PiS": {"N": [4], "X": [5]}}, {"KO": "Y", "PiS": "N"}),
    vote(1, 2, "2026-01-10", "Wniosek o przerwę w obradach",
         {"KO": {"Y": [1], "A": [2], "N": [3]}, "PiS": {"N": [4, 5]}}, {"KO": "Y", "PiS": "N"}, passed=False),
    vote(2, 1, "2026-02-01", "Głosowanie nad całością projektu ustawy (druk nr 202)",
         {"KO": {"Y": [1, 2, 3]}, "PiS": {"Y": [4], "N": [5]}}, {"KO": "Y", "PiS": "N"}),
]
MPS = [{"mp": {"id": i}} for i in range(1, 6)]
CLUBS = [{"id": "KO"}, {"id": "PiS"}]


def files(substantive={"1-1": "Kodeks karny", "2-1": "Budżet 2027: poprawka 4"}):
    return profiles.versus_files(VOTES, MPS, CLUBS, substantive)


def test_list_marks_result_substantive_and_prints():
    index = files()["glosowania-indeks.json"]
    assert [x[:3] for x in index] == [[1, 1, "2026-01-10"], [1, 2, "2026-01-10"], [2, 1, "2026-02-01"]]
    assert [x[5] for x in index] == [1, 0, 1]
    assert [x[6] for x in index] == [1, 0, 1]   # the motion for a break is not substantive
    assert index[0][7] == "druk 101" and index[1][7] == ""
    assert [x[8] for x in index] == ["Kodeks karny", "", "Budżet 2027: poprawka 4"]


def test_letters_are_each_mps_ballot_in_list_order():
    out = files()
    assert out["glosy-posla/1.json"] == "YYY"
    assert out["glosy-posla/3.json"] == "NNY"
    assert out["glosy-posla/5.json"] == "XNN"
    assert out["glosy-posla/2.json"] == "YAY"


def test_search_files_hold_the_club_then_and_its_line():
    extra = files()["szukaj-posla/3.json"]
    assert extra["c"] == ["KO"] and extra["k"] == "000" and extra["l"] == "YYY"
    # an MP of PiS in all three votes: the line is PiS's, the ballot of 5 against it in the third
    assert files()["szukaj-posla/5.json"] == {"c": ["PiS"], "k": "000", "l": "NNN"}


def test_an_mp_who_changed_club_has_both_clubs_in_order():
    votes = [vote(1, 1, "2026-01-10", "x", {"KO": {"Y": [9]}}, {"KO": "Y"}),
             vote(1, 2, "2026-01-11", "y", {"PiS": {"N": [9]}}, {"PiS": "N"}),
             vote(1, 3, "2026-01-12", "z", {"KO": {"A": [9]}}, {"KO": "Y"})]
    out = profiles.search_files(votes, [{"mp": {"id": 9}}])["szukaj-posla/9.json"]
    assert out == {"c": ["KO", "PiS"], "k": "010", "l": "YNY"}


def test_every_substantive_flag_is_off_when_none_given():
    assert all(x[6] == 0 for x in profiles.versus_files(VOTES, MPS, CLUBS)["glosowania-indeks.json"])
