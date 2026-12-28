"""Checks the data and a built site before it is uploaded: what the Sejm's API sent must hold together, and nothing
readers can see now may disappear.

    python tools/check_data.py [site] [--against URL]

1. The data (data/votings): every vote's yes, no, abstain and absent agree with its ballots, and a vote accounts for
   SEATS seats (vacancies allowed for), except quorum checks (only those present take part) and votes on a list.
2. The built site (site/api/v1): sittings numbered without gaps, each listing as many votes as it has vote files and
   as data/votings holds; MP ids unique and SITTING MPs in office; every club member an MP.
3. With --against (update.yml: the live site, SITE_URL), the built site against the published one: no sitting, vote,
   MP or bill may disappear, MPs in office may not move by more than MAX_SEATS_MOVED and no club may grow or shrink
   by more than MAX_CLUB_CHANGE. A real change that large (a club splitting) is let through by a manual run of
   update.yml with "skip_data_check"; the published copy unreachable skips this part with a warning.

Exits 1 with the list of problems. Run by update.yml before the upload and by tests.yml (parts 1 and 2) after its build.
"""
import argparse
import json
import sys
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SEATS = (430, 460)          # seats a vote accounts for: 460, less any vacant; the term's lowest so far 434
SITTING = (440, 460)        # MPs in office
MAX_SEATS_MOVED = 3         # MPs in office gained or lost in one update (an MP leaving, a successor sworn in)
MAX_CLUB_CHANGE = 5         # members a club gains or loses in one update
CODES = {"Y": "yes", "N": "no", "A": "abstain", "X": "notParticipating"}


def check_votes(data=None):
    """Part 1, on the votes (data/votings in `data`, else what the data layer reads: the files or the database):
    problems as text, and the number of votes per sitting."""
    problems, per_sitting = [], {}
    if data is not None:
        held = [json.loads(f.read_text(encoding="utf-8"))
                for f in sorted((data / "votings").glob("*.json"), key=lambda p: int(p.stem))]
    else:
        from sejmomat import store
        held = store.sittings()
    for d in held:
        s = d["sitting"]
        per_sitting[s] = len(d["votings"])
        numbers = [v["votingNumber"] for v in d["votings"]]
        if len(set(numbers)) != len(numbers):
            problems.append(f"sitting {s}: vote numbers repeat")
        for v in d["votings"]:
            name = f"vote {s}-{v['votingNumber']}"
            counted = Counter()
            for club, ballots in (v.get("ballots") or {}).items():
                for code, ids in ballots.items():
                    counted[code] += len(ids)
            for code, field in CODES.items():
                if counted[code] != v.get(field):
                    problems.append(f"{name}: {field} is {v.get(field)} but its ballots hold {counted[code]}")
            seats = sum(v.get(f) or 0 for f in CODES.values())
            quorum = "kworum" in (v.get("topic") or "").lower()
            if v.get("kind") == "ELECTRONIC" and not quorum and not SEATS[0] <= seats <= SEATS[1]:
                problems.append(f"{name}: accounts for {seats} seats (expected {SEATS[0]}-{SEATS[1]})")
    return problems, per_sitting


def read(site, name):
    return json.loads((site / "api" / "v1" / name).read_text(encoding="utf-8"))


def check_site(site, per_sitting, whole=True):
    """Part 2, on the built site's api/v1. `whole`: the data is the whole term, not a sample (SEJMOMAT_DATA)."""
    problems = []
    sittings = read(site, "sittings.json")
    numbers = [x["sitting"] for x in sittings]
    if whole and numbers != list(range(1, len(numbers) + 1)):
        problems.append(f"sittings.json: sittings not numbered 1-{len(numbers)} in order")
    elif not whole and numbers != sorted(per_sitting):
        problems.append("sittings.json: not the sample's sittings in order")
    for x in sittings:
        s = x["sitting"]
        files = len(list((site / "api" / "v1" / "votes" / str(s)).glob("*.json")))
        if not x["votes"] == files == per_sitting.get(s):
            problems.append(f"sitting {s}: sittings.json lists {x['votes']} votes, api/v1/votes/{s}/ holds {files}, "
                            f"data/votings/{s}.json {per_sitting.get(s)}")
    if set(per_sitting) - set(numbers):
        problems.append(f"data/votings has sittings the site lacks: {sorted(set(per_sitting) - set(numbers))}")
    mps = read(site, "mps.json")
    ids = [m["id"] for m in mps]
    if len(set(ids)) != len(ids):
        problems.append("mps.json: MP ids repeat")
    active = sum(1 for m in mps if m.get("active"))
    if not SITTING[0] <= active <= SITTING[1]:
        problems.append(f"mps.json: {active} MPs in office (expected {SITTING[0]}-{SITTING[1]})")
    known = set(ids)
    for c in read(site, "clubs.json"):
        unknown = set(c.get("members") or []) - known
        if unknown:
            problems.append(f"clubs.json: {c['id']} lists members who are not MPs: {sorted(unknown)[:5]}")
    return problems


def check_search(site, data):
    """Part 3, on dane/ (the comparison of two MPs, the search on an MP's page): the list of votes holds every vote of
    data/votings once, and each MP's letters (glosy-posla/<id>.json) are what the raw ballots say, vote by vote; the
    club then and its line (szukaj-posla/<id>.json) are as long, and some vote is marked substantive."""
    dane = site / "dane"
    if not (dane / "glosowania-indeks.json").is_file():
        return ["dane/glosowania-indeks.json is missing"]
    index = json.loads((dane / "glosowania-indeks.json").read_text(encoding="utf-8"))
    problems, raw, total = [], {}, 0
    for f in data.glob("votings/*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        for v in d["votings"]:
            total += 1
            for club, groups in (v.get("ballots") or {}).items():
                for code, ids in groups.items():
                    for mp in ids:
                        raw.setdefault(str(mp), {})[(d["sitting"], v["votingNumber"])] = code
    keys = [(x[0], x[1]) for x in index]
    if len(set(keys)) != len(keys):
        problems.append("glosowania-indeks.json: a vote is listed twice")
    if len(keys) != total:
        problems.append(f"glosowania-indeks.json lists {len(keys)} votes, data/votings holds {total}")
    if any(len(x) < 9 for x in index):
        problems.append("glosowania-indeks.json: a line lacks the result, the substantive flag, the prints or the name")
    if total and not any(len(x) > 6 and x[6] for x in index):
        problems.append("glosowania-indeks.json: no vote is marked substantive")
    for f in sorted((dane / "glosy-posla").glob("*.json")):
        mp = f.stem
        letters = json.loads(f.read_text(encoding="utf-8"))
        extra = json.loads((dane / "szukaj-posla" / f.name).read_text(encoding="utf-8"))
        if len(letters) != len(keys) or len(extra["k"]) != len(keys) or len(extra["l"]) != len(keys):
            problems.append(f"MP {mp}: the strings are not as long as the list of votes ({len(keys)})")
            continue
        mine = raw.get(mp, {})
        wrong = sum(1 for k, c in zip(keys, letters) if (mine.get(k) or ".") != c)
        if wrong:
            problems.append(f"MP {mp}: {wrong} of {len(keys)} letters differ from the ballots in data/votings")
    return problems


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "sejmomat-check/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def compare(site, against):
    """Part 3: the built site against the published one at `against` (its root, ending in /)."""
    base = against.rstrip("/") + "/api/v1/"
    try:
        old = {name: fetch(base + name) for name in ("sittings.json", "mps.json", "clubs.json", "bills.json")}
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"warning: the published site could not be read ({e}); not compared", file=sys.stderr)
        return []
    problems = []
    new_sittings = {x["sitting"]: x["votes"] for x in read(site, "sittings.json")}
    for x in old["sittings.json"]:
        s = x["sitting"]
        if s not in new_sittings:
            problems.append(f"sitting {s} is published but missing from this build")
        elif new_sittings[s] < x["votes"]:
            problems.append(f"sitting {s}: {x['votes']} votes published, {new_sittings[s]} in this build")
    new_mps = read(site, "mps.json")
    gone = {m["id"] for m in old["mps.json"]} - {m["id"] for m in new_mps}
    if gone:
        problems.append(f"MPs published but missing from this build: {sorted(gone)[:10]}")
    moved = abs(sum(1 for m in new_mps if m.get("active")) - sum(1 for m in old["mps.json"] if m.get("active")))
    if moved > MAX_SEATS_MOVED:
        problems.append(f"MPs in office moved by {moved} in one update (at most {MAX_SEATS_MOVED} expected)")
    gone = {b["print"] for b in old["bills.json"]} - {b["print"] for b in read(site, "bills.json")}
    if gone:
        problems.append(f"bills published but missing from this build: {sorted(gone)[:10]}")
    size = lambda clubs: {c["id"]: len(c.get("members") or []) for c in clubs if c.get("exists", True)}
    before, after = size(old["clubs.json"]), size(read(site, "clubs.json"))
    for club in sorted(set(before) | set(after)):
        change = after.get(club, 0) - before.get(club, 0)
        if abs(change) > MAX_CLUB_CHANGE:
            problems.append(f"club {club}: {before.get(club, 0)} members published, {after.get(club, 0)} in this "
                            f"build (more than {MAX_CLUB_CHANGE} at once)")
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("site", nargs="?", default="site")
    ap.add_argument("--against", help="the published site's root, to compare with (update.yml: SITE_URL)")
    ap.add_argument("--data", help="the fetched files (default: what the data layer reads, data/ or SEJMOMAT_DATA)")
    args = ap.parse_args()
    site = Path(args.site)
    if not (site / "api" / "v1" / "sittings.json").is_file():
        sys.exit(f"{site}: no built site here (python -m sejmomat build)")
    from sejmomat import store
    problems, per_sitting = check_votes(Path(args.data) if args.data else None)
    problems += check_site(site, per_sitting, whole=not store.is_sample())
    problems += check_search(site, store.DATA)
    if args.against:
        problems += compare(site, args.against)
    if problems:
        print(f"{len(problems)} problems in the data:", file=sys.stderr)
        for p in problems[:100]:
            print(f"  {p}", file=sys.stderr)
        if len(problems) > 100:
            print(f"  … and {len(problems) - 100} more", file=sys.stderr)
        sys.exit(1)
    print(f"data checked: {sum(per_sitting.values())} votes in {len(per_sitting)} sittings"
          + (f", compared with {args.against}" if args.against else ""))


if __name__ == "__main__":
    main()
