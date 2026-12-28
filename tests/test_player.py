"""Sejmplayer's day pages (sejmomat/player.py): the parts of a debate, the vote that settled an item, the data a page
gives its script. Made-up data, shaped as sitting_agendas and the captions give it."""
from sejmomat import player

DAY = "2026-12-17"


def speech(num, name, mp=None, club="", function="", start="10:00:00", end="10:01:00", rapporteur=False, unspoken=False):
    return {"num": num, "name": name, "mp": mp, "club": club, "function": function, "date": DAY,
            "start": f"{DAY}T{start}", "end": f"{DAY}T{end}", "rapporteur": rapporteur, "unspoken": unspoken}


def debate():
    return [
        speech(1, "Marszałek", function="Marszałek Sejmu", start="09:40:00", end="09:40:30"),
        speech(2, "Anna Sprawozdawczyni", 10, "KO", "Poseł Sprawozdawca", "09:41:00", "09:50:00", rapporteur=True),
        speech(3, "Jan Kowalski", 11, "PiS", "Poseł", "09:50:00", "09:55:00"),
        speech(4, "Ewa Nowak", 12, "KO", "Poseł", "09:55:00", "10:00:00"),
        speech(5, "Piotr Lewicki", 13, "Lewica", "Poseł", "10:00:00", "10:03:00"),
        speech(6, "Piotr Drugi", 14, "Lewica", "Poseł", "10:03:00", "10:04:00"),   # his club's second, in a row: shares its time
        speech(7, "Adam Krótki", 15, "PSL-TD", "Poseł", "10:04:00", "10:04:40"),  # under 75 s: the round ends
        speech(8, "Jan Kowalski", 11, "PiS", "Poseł", "10:05:00", "10:06:00"),
        speech(9, "Maria Minister", None, "", "Minister Finansów", "10:06:00", "10:10:00"),
    ]


def test_roles():
    r = player.roles(debate())
    assert r[2] == "rap"
    assert [n for n, x in r.items() if x == "club"] == [3, 4, 5, 6]
    assert r[7] == r[8] == "debate"
    assert r[1] == r[9] == "guest"


def test_no_round_with_fewer_than_three_clubs():
    r = player.roles(debate()[:4])
    assert "club" not in r.values()


def vote(n, topic, ballots, amendments=()):
    return {"votingNumber": n, "topic": topic, "amendments": list(amendments), "senate": False, "ballots": ballots}


def test_settling():
    amend = vote(1, "Poprawka 1", {}, [{"kind": "amendment"}])
    final = vote(2, "Głosowanie nad całością projektu", {})
    reject = vote(3, "Wniosek o odrzucenie projektu", {})
    assert player.settling([reject, amend, final])["votingNumber"] == 2
    assert player.settling([amend, reject])["votingNumber"] == 3
    assert player.settling([amend])["votingNumber"] == 1
    assert player.settling([]) is None


def agendas(speakers, votes, n="1", clip=True):
    clips = [(DAY, "https://example.org/playlist.m3u8?start=1797500000000&stop=1797504000000")] if clip else []
    return {72: {"groups": [{"items": [{"n": n, "kind": "Sprawozdanie", "rest": "o projekcie", "prints": ["3298"],
                                         "bill": "3298", "votes": votes, "speakers": speakers, "clips": clips}]}]}}


def test_days():
    ballots = {"PiS": {"A": [11, 20], "Y": [21]}, "KO": {"Y": [10, 12]}, "Lewica": {"Y": [13], "X": [14]}}
    rows = [{"mp": {"id": 11, "districtNum": 28, "districtName": "Częstochowa"}, "speeches": {"spoken": 101}, "switches": 0}]
    days = player.days(agendas(debate(), [vote(50, "Głosowanie nad całością projektu", ballots)]), {f"72-{DAY}": {}}, rows)
    page = days[f"72-{DAY}"]
    assert page["sitting"] == 72 and page["date"] == DAY
    assert page["items"][0]["vote"]["votingNumber"] == 50
    d = page["data"]
    assert d["key"] == f"72-{DAY}"
    item = d["items"][0]
    assert item["video"] == "https://example.org/playlist.m3u8"
    assert (item["from"], item["to"]) == (1797500000, 1797504000)
    assert item["nums"] == list(range(1, 10))
    assert item["vote"]["11"] == "A" and item["same"]["11"] == [2, 3]
    assert item["vote"]["14"] == "X"
    assert "15" not in item["vote"]   # not in the vote
    assert d["mps"]["11"] == {"d": 28, "dn": "Częstochowa", "sp": 101, "mv": 0}
    assert player.by_bill(days) == {"3298": [(f"72-{DAY}", "1", DAY)]}


def test_days_needs_captions_and_spoken_speeches():
    assert player.days(agendas(debate(), []), {}, []) == {}
    assert player.days(agendas(debate(), [], clip=False), {f"72-{DAY}": {}}, []) == {}
    written = [dict(x, unspoken=True) for x in debate()]
    assert player.days(agendas(written, []), {f"72-{DAY}": {}}, []) == {}


def test_joint_debate_shown_once():
    a = agendas(debate(), [])
    first = a[72]["groups"][0]["items"][0]
    a[72]["groups"][0]["items"].append(dict(first, n="2"))
    page = player.days(a, {f"72-{DAY}": {}}, [])[f"72-{DAY}"]
    assert [x["n"] for x in page["items"]] == ["1"]
    assert page["data"]["items"][0]["also"] == ["2"]
    assert page["segments"]["2"] is page["segments"]["1"]   # the second item's way in draws the shared debate


def test_segments():
    start = int(player._when(f"{DAY}T09:40:00").timestamp())
    segs = player.segments(debate(), start, start + 1800)
    assert segs[0] == [0.0, 1.37, "other"]                 # the Marshal: no club
    assert segs[1] == [3.33, 29.7, "KO"]                   # 09:41-09:50 of 09:40-10:10
    assert segs[-1] == [86.67, 13.03, "other"]             # the minister
    assert player.segments(debate(), start + 7200, start + 9000) == []   # nothing inside the span


def test_link():
    assert player.link(72, DAY, point="1") == f"sejmplayer/72-{DAY}.html?p=1"
    assert player.link(72, DAY, num=18) == f"sejmplayer/72-{DAY}.html?n=18"
