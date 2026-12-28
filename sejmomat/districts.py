"""The constituencies' own figures beyond the 2023 election (sejmomat/election.py): who sits for each today, the places
it covers, how its MPs voted side by side, its feed, and the files a reader's browser searches to find their
constituency by a place's name or their location (static/district.js).

Places: data/localities.json (tools/localities.py: every gmina and locality from GUS's TERYT register with its
constituency, checked against PKW's 2023 results). Shapes for the location: data/geo/okregi.json with its projection.
"""
import json
import re
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache

from .config import DATA
from .i18n import polish_key

LOCALITIES = DATA / "localities.json"
# latest votes on the whole of a law shown side by side on a constituency's page
MATRIX_VOTES = 12
# a gmina's own kinds (TERC): urban, rural, urban-rural; its town and rural area (4, 5) and a city's districts
# (dzielnica, delegatura) are parts of one
GMINA_KINDS = ("miejska", "wiejska", "miejsko-wiejska")
INDEPENDENT = "niez."
# a gmina's kind in the browser's file, as TERC numbers it (static/district.js names them)
GMINA_CODE = {"miejska": 1, "wiejska": 2, "miejsko-wiejska": 3, "miasto": 4, "obszar wiejski": 5, "dzielnica": 8, "delegatura": 9}


def fold(s):
    """Text for search, as the browser folds it (static/sm.js SM.fold): lower case, no diacritics, ł as l."""
    s = unicodedata.normalize("NFD", (s or "").lower())
    return re.sub(r"[̀-ͯ]", "", s).replace("ł", "l")


@lru_cache(maxsize=1)
def localities():
    """data/localities.json, or None without it (the search then knows only towns and constituencies)."""
    if not LOCALITIES.exists():
        return None
    return json.loads(LOCALITIES.read_text(encoding="utf-8"))


def club_order(mp_rows):
    """The clubs of the sitting MPs, largest first (ties by name), independents last: every list of clubs on these
    pages keeps this one order."""
    sizes = Counter(r["mp"].get("club") or INDEPENDENT for r in mp_rows if r["mp"].get("active"))
    return sorted(sizes, key=lambda c: (c == INDEPENDENT, -sizes[c], polish_key(c)))


def coverage(num):
    """What a constituency covers: {"powiats": n, "cities": [names], "gminas": n} (gminas: urban, rural and
    urban-rural ones; a city's districts are not counted apart)."""
    from . import geo
    g = geo.load() or {}
    powiats = [p["name"].removeprefix("powiat ") for p in g.get("powiats", {}).values() if p["district"] == num]
    cities = sorted((n for n in powiats if n[:1].isupper()), key=polish_key)
    data = localities() or {"gminas": {}}
    gminas = sum(1 for g in data["gminas"].values() if g["district"] == num and g["kind"] in GMINA_KINDS)
    return {"powiats": len(powiats) - len(cities), "cities": cities, "gminas": gminas}


def seat_clubs(mps, order):
    """[(club, n)] of the constituency's sitting MPs, in the clubs' order."""
    n = Counter(m.get("club") or INDEPENDENT for m in mps if m.get("active"))
    return [(c, n[c]) for c in order if n.get(c)]


def dominant_clubs(by_num, key, label):
    """{constituency: {"key": colour id, "name": label, "n": sitting MPs of the club with most there, "of": all of
    them}}: the club with most sitting MPs (a tie goes to the larger club nationwide; independents never count as
    a club). by_num: {number: [(club, n)]} as seat_clubs gives, key and label: a club's colour id and name."""
    out = {}
    for num, seats in by_num.items():
        clubs = [(c, n) for c, n in seats if c != INDEPENDENT]
        if clubs:
            c, n = max(clubs, key=lambda cn: cn[1])   # max keeps the first of equals: seat_clubs lists the larger club first
            out[num] = {"key": key(c), "name": label(c), "n": n, "of": sum(k for _, k in seats)}
    return out


def _code_of(v):
    """{mp id: "Y" | "N" | "A" | "X"} of a vote."""
    return {mp: code for groups in (v.get("ballots") or {}).values() for code, ids in groups.items() for mp in ids}


LAW = re.compile(r"^(?:projekt |zmiana |)(?:niektórych )?ustaw", re.I)


def vote_matrix(mps, all_votes, bill_by_root, n=MATRIX_VOTES):
    """The latest n votes on the whole of a law (the last one of each bill) with each sitting MP's vote, newest first:
    [{"v", "title", "codes": [code or None per MP], "split": True when the constituency's MPs who voted did not all
    vote the same way, "odd": [True for an MP who voted otherwise than most of them]}]. An MP who was not yet in the
    Sejm has None."""
    from .social import short_title
    ids = [m["id"] for m in mps]
    out, seen = [], set()
    for v in reversed(all_votes):
        if not v.get("ballots") or not v.get("motion") or v["motion"][0] != "final":
            continue
        key = v.get("bill") or v["agenda"]
        if key in seen:
            continue
        seen.add(key)
        code = _code_of(v)
        codes = [code.get(i) for i in ids]
        bill = bill_by_root.get(v.get("bill"))
        title = short_title(bill["title"]) if bill else v["agenda"]
        if not LAW.search(title[:60]):   # resolutions and reports, also voted on as a whole, are not laws
            continue
        cast = Counter(c for c in codes if c in ("Y", "N", "A"))
        common = cast.most_common(2)
        # who voted otherwise than most of the constituency's MPs (none marked on a tie)
        most = common[0][0] if common and (len(common) == 1 or common[0][1] > common[1][1]) else None
        out.append({"v": v, "title": title, "codes": codes,
                    "split": len(cast) > 1, "odd": [bool(most) and c in cast and c != most for c in codes]})
        if len(out) == n:
            break
    return out


def feed_items(d, matrix, mp_rows, vote_link, mp_link):
    """The RSS items of a constituency: its MPs' votes on the whole of laws (matrix) and their interpellations and
    written questions, newest first."""
    names = {m["id"]: m["firstLastName"] for m in d["mps"]}
    active = [m for m in d["mps"] if m.get("active")]
    items = []
    for row in matrix:
        v, count = row["v"], Counter(c for c in row["codes"] if c)
        parts = [f"{label} {count[c]}" for c, label in (("Y", "za"), ("N", "przeciw"), ("A", "wstrzymało się"), ("X", "nie głosowało")) if count[c]]
        by = "; ".join(f"{m['firstLastName']}: {dict(Y='za', N='przeciw', A='wstrzymał się', X='nie głosował').get(c, '')}"
                       for m, c in zip(active, row["codes"]) if c)
        items.append({"title": f"Głosowanie: {row['title']}", "link": vote_link(v), "date": v["date"],
                      "description": f"Posłowie okręgu: {', '.join(parts)}. {by}."})
    for r in mp_rows:
        if r["mp"]["id"] not in names or not r["mp"].get("active"):
            continue
        for q in r.get("questions", [])[:20]:
            # the Sejm's titles already say what it is ("Interpelacja w sprawie …"), so the item leads with its author
            items.append({"title": f"{names[r['mp']['id']]}: {q['title']}", "link": q.get("web") or mp_link(r["mp"]["id"]), "date": q["date"],
                          "description": f"Nr {q['num']}.", "guid": f"q-{q.get('kind')}-{q['num']}"})
    return items


def browser_files(districts):
    """{path under dane/okregi/: document} for static/district.js:
    - "okregi.json": every constituency's name and voivodeship, its sitting MPs ([id, name, club]), the powiats
      ([name, voivodeship's index, constituency]) and the gminas ([name, kind (GMINA_CODE), powiat's index]), loaded
      when a reader starts typing;
    - "m-<letter>.json": the localities whose folded name starts with that letter, [name, kind, gmina's index, the
      locality it is part of], loaded with the first letter typed;
    - "ksztalty.json": the constituencies' outlines and the projection, loaded only to place the reader's location."""
    from . import geo
    out = {}
    head = {"d": {str(d["num"]): [d["name"], d["voivodeship"]] for d in districts},
            "mps": {str(d["num"]): [[m["id"], m["firstLastName"], m.get("club") or INDEPENDENT]
                                    for m in d["mps"] if m.get("active")] for d in districts},
            "w": [], "p": [], "g": []}
    data = localities()
    if data:
        index, powiats = {}, {}
        for code, g in data["gminas"].items():
            if g["voivodeship"] not in head["w"]:
                head["w"].append(g["voivodeship"])
            if code[:4] not in powiats:
                powiats[code[:4]] = len(head["p"])
                head["p"].append([g["powiat"], head["w"].index(g["voivodeship"]), g["district"]])
            index[code] = len(head["g"])
            head["g"].append([g["name"], GMINA_CODE.get(g["kind"], 0), powiats[code[:4]]])
        letters = defaultdict(list)
        for code, rows in data["localities"].items():
            seen = set()
            for row in rows:
                key = (row[0], row[2] if len(row) > 2 else "")
                if key in seen:
                    continue
                seen.add(key)
                first = fold(row[0])[:1] or "_"
                letters[first if first.isalpha() else "_"].append([row[0], row[1], index[code]] + row[2:])
        for letter, rows in letters.items():
            rows.sort(key=lambda r: (fold(r[0]), r[1]))
            out[f"m-{letter}.json"] = rows
        head["letters"] = sorted(letters)
    out["okregi.json"] = head
    g = geo.load()
    if g and g.get("projection"):
        out["ksztalty.json"] = {"projection": g["projection"], "d": {n: d["zoom"] for n, d in g["districts"].items()}}
    return out
