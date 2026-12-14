"""The Sejm's 41 constituencies by place, into data/districts.json: for each constituency the
cities with powiat rights, the powiats and their seats, so a reader can find the MPs of a
town that is not the constituency's seat (Grudziądz is in no. 5, "Toruń"; Gliwice in no. 29,
"Katowice"). Used by the MP list and the seating plan's search (sejmomat/interests.py).

    python tools/districts.py          # the constituencies not yet in the file
    python tools/districts.py --all    # every one again
    python tools/districts.py --population   # only the towns' populations, for the file as it is

Read once from Polish Wikipedia: each constituency's article names its cities and powiats
(as in the Electoral Code's annex), and each powiat's article its seat. About 400 requests,
a few minutes; redo it if the constituencies are redrawn. Prints anything it could not read.
Each constituency also gets "population": {town: inhabitants}, from the infobox of the town's
article ("liczba ludności"), so a search lists the bigger of two towns first (Nowy Targ before
Nowy Dwór Gdański); about 7 requests, 50 towns each.
"""
import json
import re
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "districts.json"
API = "https://pl.wikipedia.org/w/api.php"
session = requests.Session()
session.headers["User-Agent"] = "sejmomat (open data viewer; https://sejmomat.pl)"


def wikitext(title):
    for attempt in range(3):
        try:
            r = session.get(API, params={"action": "parse", "page": title, "prop": "wikitext", "redirects": 1,
                                         "format": "json"}, timeout=30)
            r.raise_for_status()
            data = r.json()
            if "error" in data:
                return None
            return data["parse"]["wikitext"]["*"]
        except requests.RequestException:
            time.sleep(2 + attempt * 3)
    return None


LINK_RE = re.compile(r"\[\[([^\]|#]+)(?:\|[^\]]*)?\]\]")


def district(num):
    """The cities with powiat rights and the powiats (their article titles) of one constituency."""
    text = wikitext(f"Okręg wyborczy nr {num} do Sejmu Rzeczypospolitej Polskiej")
    if not text:
        return None
    # the sentence that begins "Okręg … obejmuje obszar …" up to the voivodeship in brackets
    m = re.search(r"obejmuje(.*?)\(\[\[województwo", text, re.S)
    if not m:
        # a whole voivodeship ("obejmuje obszar [[Województwo lubuskie|…]]"): its powiats, whose
        # seats include its cities with powiat rights (picked out in main by powiat_cities)
        whole = re.search(r"obejmuje obszar \[\[[Ww]ojewództwo ([^\]|]+)", text)
        return ([], voivodeship_powiats(whole.group(1).strip())) if whole else None
    cities, powiats = [], []
    for title in LINK_RE.findall(m.group(1)):
        t = title.strip()
        if t.lower().startswith("powiat"):
            powiats.append(t[0].upper() + t[1:])
        elif not t.lower().startswith(("województwo", "miasto na prawach", "statek", "zagranic")):
            cities.append(t)
    return cities, powiats


def powiat_cities():
    """Every city with powiat rights: the articles linked from Wikipedia's article on them (with
    other links, so only ever intersected with a constituency's seats)."""
    r = session.get(API, params={"action": "parse", "page": "Miasto na prawach powiatu", "prop": "links",
                                 "redirects": 1, "format": "json"}, timeout=30)
    return {town(x["*"]) for x in r.json()["parse"]["links"] if x["ns"] == 0}


def voivodeship_powiats(name):
    """The powiats of a voivodeship ("lubuskie"), from Wikipedia's category of them."""
    locative = {"lubuskie": "lubuskim", "opolskie": "opolskim", "podlaskie": "podlaskim", "świętokrzyskie": "świętokrzyskim"}
    r = session.get(API, params={"action": "query", "list": "categorymembers", "cmlimit": 100, "format": "json",
                                 "cmtitle": f"Kategoria:Powiaty w województwie {locative.get(name, name)}"}, timeout=30)
    return [m["title"] for m in r.json()["query"]["categorymembers"] if m["ns"] == 0 and m["title"].startswith("Powiat ")]


def seat(powiat):
    """A powiat's seat, from its article's infobox."""
    text = wikitext(powiat)
    m = text and re.search(r"\|\s*siedziba\s*=\s*\[\[([^\]|]+)", text)
    return m.group(1).strip() if m else None


POP_RE = re.compile(r"\|\s*liczba ludności\s*=\s*(?:ok\.\s*)?(?:\{\{nowrap\|)?(\d[\d \u00a0.]*)")


def leads(titles):
    """{title asked: section 0 of its article}, following redirects; 50 titles a request."""
    out = {}
    for i in range(0, len(titles), 50):
        batch = titles[i:i + 50]
        r = session.get(API, params={"action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main",
                                     "rvsection": 0, "redirects": 1, "format": "json", "formatversion": 2,
                                     "titles": "|".join(batch)}, timeout=60)
        q = r.json()["query"]
        back = {x["to"]: x["from"] for x in q.get("redirects", []) + q.get("normalized", [])}
        for page in q["pages"]:
            text = (page.get("revisions") or [{}])[0].get("slots", {}).get("main", {}).get("content", "")
            out[back.get(page["title"], page["title"])] = text
        time.sleep(0.5)
    return out


def populations(names):
    """{town: inhabitants} from the infobox of each town's article. A name whose page is not the
    town's (a disambiguation page: Jarosław, Lubań, Piła) is the one town among "<name> (miasto)"
    and the pages it links as "<name> (…)" that has a town infobox; none, or more than one, and the
    town is left out."""
    pop = lambda text: (m := "miasto infobox" in text and POP_RE.search(text.replace("&nbsp;", " "))) and int(re.sub(r"\D", "", m.group(1)))
    out, options = {}, {}
    for name, text in leads(names).items():
        if pop(text):
            out[name] = pop(text)
        else:   # "<name> (miasto)", or the pages a disambiguation page links
            options[name] = sorted({f"{name} (miasto)"} | set(re.findall(r"\[\[(" + re.escape(name) + r" \([^)\]|]+\))", text)))
    found = leads(sorted({t for ts in options.values() for t in ts}))
    for name, titles in options.items():
        towns = [pop(found.get(t, "")) for t in titles if pop(found.get(t, ""))]
        if len(towns) == 1:
            out[name] = towns[0]
    return out


def add_populations(out):
    """Fills each constituency's "population"; prints the towns it could not read."""
    names = sorted({t for d in out.values() for t in d["cities"] + d["seats"]})
    pop = populations(names)
    for d in out.values():
        d["population"] = {t: pop[t] for t in sorted(set(d["cities"] + d["seats"])) if t in pop}
    return [f"population of {t}" for t in names if t not in pop]


def town(title):
    """The town's name from its article's title: "Brodnica (miasto)" → "Brodnica"."""
    return re.sub(r"\s*\(.*\)$", "", title)


def main():
    # constituencies already read are kept (python tools/districts.py --all reads them all again)
    out = {} if "--all" in sys.argv or not OUT.exists() else json.loads(OUT.read_text(encoding="utf-8"))
    missing = []
    if "--population" in sys.argv:
        missing = add_populations(out)
        OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        for m in missing:
            print("not read:", m)
        return
    for num in range(1, 42):
        if str(num) in out:
            continue
        got = district(num)
        if not got:
            missing.append(f"constituency {num}")
            continue
        cities, powiats = got
        seats = []
        for p in powiats:
            s = seat(p)
            if s:
                seats.append(town(s))
            else:
                missing.append(f"{num}: seat of {p}")
            time.sleep(0.2)
        if not cities:   # a whole voivodeship: its cities with powiat rights are among the seats
            cities = sorted(set(seats) & powiat_cities())
        out[str(num)] = {"cities": sorted({town(c) for c in cities}), "powiats": sorted(town(p).split(" ", 1)[1] for p in powiats),
                    "seats": sorted(set(seats))}
        print(num, len(cities), "cities,", len(powiats), "powiats", file=sys.stderr)
    out = dict(sorted(out.items(), key=lambda kv: int(kv[0])))
    missing += add_populations(out)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for m in missing:
        print("not read:", m)


if __name__ == "__main__":
    main()
