"""Every gmina and locality of Poland with its Sejm constituency, into data/localities.json, so a reader can find
their constituency by typing where they live (okregi.html and the header's "Twoi posłowie" window, static/district.js).

    python tools/localities.py

Sources, both public and free to reuse:
- GUS's TERYT register (eteryt.stat.gov.pl, "Pliki pełne", the official versions): TERC, the units (voivodeships,
  powiats, gminas), and SIMC, the localities with their gmina. The download is the page's own form, sent back as a
  browser would (the register has no plain links); two zip files, about 3.5 MB.
- PKW's results of the 2023 Sejm election by gmina (sejmsenat2023.pkw.gov.pl, "Dane w arkuszach"), about 150 KB:
  the constituency each gmina voted in.

A constituency is made of whole powiats (Electoral Code, annex 1), so a gmina's constituency is its powiat's, and
the powiat's comes from data/geo/okregi.json (tools/geo.py). The run checks that against PKW: every gmina that voted
in 2023 must have voted in exactly one constituency, the same as its powiat's, or nothing is written. Gminas PKW does
not list on their own (the districts of the big cities, gminas made since) follow their powiat.

Localities: every one SIMC lists, also the parts of a locality ("część wsi", a city's quarter), which keep the name of
the locality they belong to. Redo it when the register changes enough to matter (new gminas, renamed places).
"""
import csv
import html
import io
import json
import re
import sys
import zipfile
from collections import defaultdict
from datetime import date
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "localities.json"
GEO = ROOT / "data" / "geo" / "okregi.json"
TERYT = ("https://eteryt.stat.gov.pl/eTeryt/rejestr_teryt/udostepnianie_danych/baza_teryt/uzytkownicy_indywidualni/"
         "pobieranie/pliki_pelne.aspx?contrast=default")
PKW = "https://sejmsenat2023.pkw.gov.pl/sejmsenat2023/data/csv/wyniki_gl_na_listy_po_gminach_sejm_csv.zip"
session = requests.Session()
session.headers["User-Agent"] = "sejmomat (open data viewer; https://sejmomat.pl)"

# TERC's kinds of gmina (the code's last digit), shortened as a reader would say them
GMINA_KIND = {"1": "miejska", "2": "wiejska", "3": "miejsko-wiejska", "4": "miasto", "5": "obszar wiejski",
              "8": "dzielnica", "9": "delegatura"}
# SIMC's kinds of locality (RM): the ones a reader would call a town or a village keep their kind as a number in the
# file (0 a town, 1 a village, 2 anything else, 3 a part of another locality), so the search can list towns first
TOWN, VILLAGE, OTHER, PART = 0, 1, 2, 3
TOWN_KINDS = {"96", "95", "98"}   # miasto, dzielnica m.st. Warszawy, delegatura


def _csv(raw):
    """The CSV file inside a TERYT or PKW zip, as rows."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
        text = z.read(name).decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text), delimiter=";"))


def fetch_teryt():
    """(TERC rows, SIMC rows, the register's date) from the official full files."""
    page = session.get(TERYT, timeout=60)
    page.raise_for_status()
    form = {}
    for tag in re.findall(r"<input[^>]*>", page.text):
        name, value = re.search(r'name="([^"]*)"', tag), re.search(r'value="([^"]*)"', tag)
        if name and ('type="hidden"' in tag or name[1].endswith("TBData")):
            form[name[1]] = html.unescape(value[1]) if value else ""
    out = []
    for button in ("BTERCUrzedowyPobierz", "BSIMCUrzedowyPobierz"):
        r = session.post(TERYT, data={**form, "__EVENTTARGET": f"ctl00$body${button}", "__EVENTARGUMENT": ""}, timeout=300)
        r.raise_for_status()
        if not r.content.startswith(b"PK"):
            sys.exit(f"TERYT: {button} gave no zip file")
        out.append(_csv(r.content))
    terc, simc = out
    return terc, simc, max(r["STAN_NA"] for r in terc)


def fetch_pkw():
    """{gmina's six-digit TERYT code: {constituencies it voted in}} from the 2023 results by gmina."""
    r = session.get(PKW, timeout=120)
    r.raise_for_status()
    voted = defaultdict(set)
    for row in _csv(r.content):
        code = row["TERYT Gminy"].strip().zfill(6)
        if code != "000000":   # abroad and ships, counted in Warszawa (19)
            voted[code].add(int(row["Nr okręgu"]))
    return voted


def build(terc, simc, stamp, voted):
    powiat_district = {code: p["district"] for code, p in json.loads(GEO.read_text(encoding="utf-8"))["powiats"].items()}
    voivodeships = {r["WOJ"]: r["NAZWA"].lower() for r in terc if not r["POW"]}
    powiats = {r["WOJ"] + r["POW"]: r["NAZWA"] for r in terc if r["POW"] and not r["GMI"]}
    if set(powiats) != set(powiat_district):
        sys.exit(f"powiats differ from data/geo/okregi.json: {sorted(set(powiats) ^ set(powiat_district))}")
    # every gmina PKW lists voted in one constituency, its powiat's
    problems = [f"{code}: {sorted(ds)} (powiat {powiat_district.get(code[:4])})" for code, ds in voted.items()
                if len(ds) != 1 or powiat_district.get(code[:4]) not in ds]
    if problems:
        sys.exit("gminas whose constituency is not their powiat's:\n" + "\n".join(problems))
    gminas = {}
    for r in terc:
        if r["GMI"] and r["RODZ"]:
            code = r["WOJ"] + r["POW"] + r["GMI"] + r["RODZ"]
            gminas[code] = {"name": r["NAZWA"], "kind": GMINA_KIND.get(r["RODZ"], r["NAZWA_DOD"]),
                            "powiat": powiats[code[:4]], "voivodeship": voivodeships[code[:2]],
                            "district": powiat_district[code[:4]]}
    names = {r["SYM"]: r["NAZWA"] for r in simc}
    localities = defaultdict(list)
    for r in simc:
        code = r["WOJ"] + r["POW"] + r["GMI"] + r["RODZ_GMI"]
        if code not in gminas:
            sys.exit(f"SIMC {r['SYM']} {r['NAZWA']}: no gmina {code}")
        if r["SYM"] != r["SYMPOD"]:
            row = [r["NAZWA"], PART, names.get(r["SYMPOD"], "")]
        else:
            row = [r["NAZWA"], TOWN if r["RM"] in TOWN_KINDS else VILLAGE if r["RM"] == "01" else OTHER]
        localities[code].append(row)
    for rows in localities.values():
        rows.sort(key=lambda row: (row[1], row[0]))
    unvoted = sorted(c for c in gminas if c[:6] not in voted)
    print(f"{len(gminas)} gminas ({len(unvoted)} not listed by PKW, by their powiat), "
          f"{sum(len(v) for v in localities.values())} localities, register as of {stamp}")
    return {"source": f"GUS, TERYT (TERC, SIMC), stan na {stamp}; PKW, wybory do Sejmu 2023 według gmin",
            "fetched": date.today().isoformat(), "gminas": gminas, "localities": dict(sorted(localities.items()))}


def main():
    terc, simc, stamp = fetch_teryt()
    out = build(terc, simc, stamp, fetch_pkw())
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
