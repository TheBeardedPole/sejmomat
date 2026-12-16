"""tools/check_data.py on a small made-up term: what stops an upload and what does not."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_data", ROOT / "tools" / "check_data.py")
check_data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_data)

MPS = list(range(1, 461))


def vote(n, yes=230, no=200, abstain=10, kind="ELECTRONIC", topic="poprawka 1", seats=460):
    """A vote: the first `yes` MPs for, then `no` against, `abstain`, the rest of `seats` absent."""
    absent = seats - yes - no - abstain
    ids = iter(MPS)
    ballots = {"KO": {c: [next(ids) for _ in range(k)] for c, k in (("Y", yes), ("N", no), ("A", abstain), ("X", absent))}}
    return {"votingNumber": n, "kind": kind, "topic": topic, "yes": yes, "no": no, "abstain": abstain,
            "notParticipating": absent, "ballots": ballots}


def term(root, votings=None, mps=None, clubs=None, bills=None):
    """data/ and site/ for one sitting of two votes (or as given)."""
    votings = votings or [vote(1), vote(2)]
    (root / "data" / "votings").mkdir(parents=True)
    (root / "data" / "votings" / "1.json").write_text(json.dumps({"sitting": 1, "votings": votings}))
    api = root / "site" / "api" / "v1"
    (api / "votes" / "1").mkdir(parents=True)
    for v in votings:
        (api / "votes" / "1" / f"{v['votingNumber']}.json").write_text("{}")
    files = {"sittings.json": [{"sitting": 1, "votes": len(votings)}],
             "mps.json": mps or [{"id": i, "active": True} for i in MPS],
             "clubs.json": clubs or [{"id": "KO", "exists": True, "members": MPS[:157]}],
             "bills.json": bills or [{"print": "1"}, {"print": "2"}]}
    for name, value in files.items():
        (api / name).write_text(json.dumps(value))
    return root


def run(root, against=None):
    problems, per = check_data.check_votes(root / "data")
    problems += check_data.check_site(root / "site", per)
    if against:
        problems += check_data.compare(root / "site", (against / "site").as_uri())
    return problems


def test_a_sound_term_passes(tmp_path):
    t = term(tmp_path / "now")
    assert run(t) == []
    assert run(t, against=t) == []


def test_totals_must_match_ballots_and_seats(tmp_path):
    bad = vote(2)
    bad["yes"] += 1   # one more than its ballots
    t = term(tmp_path, [vote(1), bad, vote(3, seats=300), vote(4, yes=40, no=0, abstain=0, seats=40, topic="Głosowanie kworum"),
                        vote(5, yes=150, no=100, abstain=0, seats=300, kind="ON_LIST")])
    problems = run(t)
    assert any("1-2: yes is 231 but its ballots hold 230" in p for p in problems)
    assert any("1-3: accounts for 300 seats" in p for p in problems)
    assert not any("1-4" in p or "1-5" in p for p in problems)   # a quorum check, a vote on a list


def test_nothing_published_may_disappear(tmp_path):
    old = term(tmp_path / "old", [vote(1), vote(2), vote(3)],
               mps=[{"id": i, "active": True} for i in MPS] + [{"id": 999, "active": False}])
    new = term(tmp_path / "new", bills=[{"print": "1"}])
    problems = run(new, against=old)
    assert any("sitting 1: 3 votes published, 2 in this build" in p for p in problems)
    assert any("MPs published but missing" in p and "999" in p for p in problems)
    assert any("bills published but missing" in p and "'2'" in p for p in problems)


def test_a_sharp_club_change_stops_it(tmp_path):
    old = term(tmp_path / "old")
    new = term(tmp_path / "new", clubs=[{"id": "KO", "exists": True, "members": MPS[:140]},
                                        {"id": "Nowy", "exists": True, "members": MPS[140:157]}])
    problems = run(new, against=old)
    assert any("club KO: 157 members published, 140" in p for p in problems)
    assert any("club Nowy: 0 members published, 17" in p for p in problems)


def test_published_site_unreachable_is_only_a_warning(tmp_path, capsys):
    t = term(tmp_path / "now")
    assert check_data.compare(t / "site", "http://127.0.0.1:9/") == []
    assert "not compared" in capsys.readouterr().err
