"""The 2023 Sejm election from the National Electoral Commission (PKW), into data/election_2023.json:
for each of the 41 constituencies its seats, the count (electorate, ballots, valid votes) and the votes
for each committee's list, and every candidate with their place on the list and their votes. Read by
sejmomat/election.py, which matches MPs to their candidacy.

    python tools/pkw.py

Read once: the election is over and the files do not change (PKW's results site, "Dane w arkuszach":
https://sejmsenat2023.pkw.gov.pl/sejmsenat2023/pl/dane_w_arkuszach). Three small zip files, about
130 KB: the constituencies (seats), the lists' votes by constituency, the candidates' votes by
constituency. A candidate's place on the list is their column's order within the committee's columns.
Each list's candidates add up to its votes except two (constituency 1, Bezpartyjni Samorządowcy, 2,439
short; constituency 8, Konfederacja, 129): PKW's candidates' file lacks some votes there; the lists'
own totals are the official ones, used for seats.
"""
import csv
import io
import json
import re
import sys
import zipfile
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "election_2023.json"
BASE = "https://sejmsenat2023.pkw.gov.pl/sejmsenat2023/data/csv/"
PAGE = "https://sejmsenat2023.pkw.gov.pl/sejmsenat2023/pl/dane_w_arkuszach"
session = requests.Session()
session.headers["User-Agent"] = "sejmomat (open data viewer; https://sejmomat.pl)"

# The committees, by a key of our own: the lists' file and the candidates' file name them differently
# ("KOALICYJNY KOMITET WYBORCZY TRZECIA DROGA …" / "KKW TRZECIA DROGA PSL-PL2050 …"), so each is found
# by a pattern. Names as the committees were registered (proper names, not translated).
COMMITTEES = [
    ("PiS", r"PRAWO I SPRAWIEDLIWO", "Prawo i Sprawiedliwość"),
    ("KO", r"KOALICJA OBYWATELSKA", "Koalicja Obywatelska"),
    ("TD", r"TRZECIA DROGA", "Trzecia Droga"),
    ("NL", r"NOWA LEWICA", "Nowa Lewica"),
    ("Konf", r"KONFEDERACJA", "Konfederacja Wolność i Niepodległość"),
    ("BS", r"BEZPARTYJNI SAMORZ", "Bezpartyjni Samorządowcy"),
    ("PJJ", r"POLSKA JEST JEDNA", "Polska Jest Jedna"),
    ("RDiP", r"RDIP|RUCH\w* DOBROBYTU", "Ruch Dobrobytu i Pokoju"),
    ("NK", r"NORMALNY KRAJ", "Normalny Kraj"),
    ("AP", r"ANTYPARTIA", "Antypartia"),
    ("RNP", r"RUCH NAPRAWY POLSKI", "Ruch Naprawy Polski"),
    ("MN", r"MNIEJSZO\w+ NIEMIECKA", "Mniejszość Niemiecka"),
]
# national thresholds (Electoral Code art. 196): 5% for a party's committee, 8% for a coalition's;
# a national minority's committee is exempt (art. 197)
KIND = {"KO": "coalition", "TD": "coalition", "MN": "minority"}


def committee(text):
    for key, pattern, _ in COMMITTEES:
        if re.search(pattern, text):
            return key
    raise ValueError(f"unknown committee: {text}")


def table(name):
    """The rows of a PKW file (zip of semicolon-separated UTF-8 CSVs, header first) as {file: rows}."""
    r = session.get(f"{BASE}{name}_csv.zip", timeout=60)
    r.raise_for_status()
    out = {}
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        for f in z.namelist():
            if f.endswith(".csv"):
                out[f] = list(csv.reader(io.StringIO(z.read(f).decode("utf-8-sig")), delimiter=";"))
    return out


def number(v):
    return int(v) if v.strip() else 0


def main():
    districts = {}
    (seats_rows,) = table("okregi_sejm").values()
    for row in seats_rows[1:]:
        districts[row[0]] = {"seats": int(row[1]), "seat": row[6]}

    (lists_rows,) = table("wyniki_gl_na_listy_po_okregach_sejm").values()
    head = lists_rows[0]
    col = {h: i for i, h in enumerate(head)}
    first_list = col["Liczba głosów ważnych oddanych łącznie na wszystkie listy kandydatów"] + 1
    for row in lists_rows[1:]:
        d = districts[row[0]]
        d.update({
            "electorate": number(row[col["Liczba wyborców uprawnionych do głosowania"]]),
            "ballots": number(row[col["Liczba kart wyjętych z urny"]]),
            "validBallots": number(row[col["Liczba kart ważnych"]]),
            "invalidVotes": number(row[col["Liczba głosów nieważnych"]]),
            "validVotes": number(row[first_list - 1]),
            # only the lists registered in this constituency (the others' cells are empty)
            "lists": {committee(h): number(v) for h, v in zip(head[first_list:], row[first_list:]) if v.strip()},
        })

    candidates = {}
    for rows in table("wyniki_gl_na_kandydatow_po_okregach_sejm").values():
        head, row = rows[0], rows[1]
        place = {}
        out = []
        for h, v in zip(head[3:], row[3:]):
            name, comm = h.rsplit(" - ", 1)
            key = committee(comm)
            place[key] = place.get(key, 0) + 1
            # "KOWALSKA-NOWAK Anna Maria": the surname in capitals, then the given names
            words = name.split(" ")
            n = next(i for i, w in enumerate(words) if not w.isupper() or len(w) == 1 and i > 0)
            out.append([key, place[key], " ".join(words[:n]), " ".join(words[n:]), number(v)])
        candidates[row[0]] = out
        # each list's candidates add up to the list's votes
        for key, votes in districts[row[0]]["lists"].items():
            got = sum(c[4] for c in out if c[0] == key)
            if got != votes:
                print(f"constituency {row[0]}: {key} candidates {got}, list {votes}", file=sys.stderr)

    data = {
        "source": PAGE, "date": "2023-10-15",
        "committees": {key: {"name": name, "kind": KIND.get(key, "party")} for key, _, name in COMMITTEES},
        "districts": {k: districts[k] for k in sorted(districts, key=int)},
        "candidates": {k: candidates[k] for k in sorted(candidates, key=int)},
    }
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    n = sum(len(c) for c in candidates.values())
    print(f"{OUT.relative_to(ROOT)}: {len(districts)} constituencies, {sum(d['seats'] for d in districts.values())} seats, "
          f"{n} candidates, {sum(d['validVotes'] for d in districts.values()):,} valid votes")


if __name__ == "__main__":
    main()
