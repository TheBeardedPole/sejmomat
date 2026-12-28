"""The constituencies' shapes (data/geo/okregi.json, made by tools/geo.py from GUGiK's boundaries) and the measures
the map of okregi.html can show. Templates draw the maps (templates/_map.html); static/map.js switches the measure.

A measure ("layer") is a fill per constituency, a value to show for each, and a legend. Colours are CSS values, so
the maps follow the reader's theme and look: a list's colour is its club's (--c-<id>), a number's a step between the
page's surface and its accent colour.
"""
import json
from functools import lru_cache

from .config import DATA
from .i18n import N_

PATH = DATA / "geo" / "okregi.json"
STEPS = 5
# the 2023 committees shown in the colour of the club their MPs mostly sit in
LIST_CLUB = {"PiS": "PiS", "KO": "KO", "TD": "Polska2050", "NL": "Lewica", "Konf": "Konfederacja"}
# the city constituencies too small to see on the country map (Warszawa, Łódź): drawn again, larger, in a corner
INSETS = (19, 9)


@lru_cache(maxsize=1)
def load():
    """The shapes, or None when data/geo/okregi.json is missing (the maps are then left out)."""
    if not PATH.exists():
        return None
    g = json.loads(PATH.read_text(encoding="utf-8"))
    # the insets: a box each in the bottom left corner (empty sea of the map there), the constituency scaled to fit
    size, gap, height = 120, 10, g["viewBox"][3]
    g["insets"] = []
    for i, num in enumerate(INSETS):
        x0, y0, x1, y1 = g["districts"][str(num)]["bbox"]
        k = (size - 20) / max(x1 - x0, y1 - y0)
        bx, by = gap + i * (size + gap), height - size - gap
        tx, ty = bx + (size - (x1 - x0) * k) / 2 - x0 * k, by + (size - (y1 - y0) * k) / 2 - y0 * k
        g["insets"].append({"num": str(num), "x": bx, "y": by, "size": size,
                            "transform": f"translate({tx:.1f},{ty:.1f}) scale({k:.3f})"})
    return g


def powiats_of(num):
    """The powiats and cities of a constituency, as {"name", "city", "d"}, cities last."""
    g = load()
    out = []
    for p in (g or {}).get("powiats", {}).values():
        if p["district"] == num:
            name = p["name"].removeprefix("powiat ")
            out.append({"name": name, "city": name[:1].isupper(), "d": p["d"]})
    return sorted(out, key=lambda p: p["city"])


def _steps(values, quantiles):
    """[(low, high)] * STEPS: equal steps from the lowest value to the highest, or (quantiles) about as many
    constituencies in each step, each step from its lowest value to its highest, so that one far from the rest
    (Warszawa's voters per seat) does not leave the others in one colour."""
    if quantiles and len(values) >= STEPS:
        ranked = sorted(values)
        cut = [round(i * len(ranked) / STEPS) for i in range(STEPS + 1)]
        return [(ranked[a], ranked[b - 1]) for a, b in zip(cut, cut[1:])]
    lo, hi = min(values), max(values)
    width = (hi - lo) / STEPS or 1
    return [(lo + i * width, lo + (i + 1) * width) for i in range(STEPS)]


def _shade(i):
    """The i-th of STEPS colours, from a little accent on the surface to the full accent."""
    return f"color-mix(in oklab, var(--accent) {round(20 + 80 * i / (STEPS - 1))}%, var(--surface))"


def _numeric(key, label, kind, values, quantiles=True):
    """A measure of numbers in STEPS steps (_steps), a shade each."""
    steps = _steps(list(values.values()), quantiles)
    def step(v):
        return next((i for i, (lo, hi) in enumerate(steps) if v <= hi), STEPS - 1)
    return {"key": key, "label": label, "kind": kind,
            "fill": {n: _shade(step(v)) for n, v in values.items()}, "value": values,
            "legend": [{"fill": _shade(i), "low": lo, "high": hi} for i, (lo, hi) in enumerate(steps)]}


def layers(districts, dominant=None):
    """The measures of the country map, from election.districts(): the list with most votes in 2023, turnout,
    seats, voters per seat (where one vote weighs more or less), and (with `dominant`, {number: {"key": colour id,
    "name": label, "n": its MPs, "of": all sitting MPs}} from districts.dominant_clubs) the club with most sitting
    MPs today. Each has a `short` label for the buttons."""
    if not districts:
        return []
    winner = {d["num"]: d["lists"][0] for d in districts if d["lists"]}
    won = sorted({w["key"] for w in winner.values()})
    out = [{
        "key": "lista", "label": N_("Lista z największą liczbą głosów (2023)"), "short": N_("Lista lider"), "kind": "list",
        "fill": {n: f"var(--c-{LIST_CLUB.get(w['key'], 'other')})" for n, w in winner.items()},
        "value": {n: {"name": w["name"], "share": w["share"]} for n, w in winner.items()},
        "legend": [{"fill": f"var(--c-{LIST_CLUB.get(k, 'other')})",
                    "name": next(w["name"] for w in winner.values() if w["key"] == k),
                    "count": sum(1 for w in winner.values() if w["key"] == k)} for k in won],
    }]
    out.append(_numeric("frekwencja", N_("Frekwencja w wyborach 2023"), "pct", {d["num"]: d["turnout"] for d in districts}))
    out[-1]["short"] = N_("Frekwencja")
    out.append(_numeric("mandaty", N_("Liczba mandatów"), "num", {d["num"]: d["seats"] for d in districts}, quantiles=False))
    out[-1]["short"] = N_("Mandaty")
    out.append(_numeric("na-mandat", N_("Uprawnionych do głosowania na jeden mandat"), "num",
                        {d["num"]: round(d["electorate"] / d["seats"]) for d in districts if d["seats"]}))
    out[-1]["short"] = N_("Wyborców na mandat")
    if dominant:
        counts = {}
        for v in dominant.values():
            counts.setdefault(v["key"], [v["name"], 0])[1] += 1
        out.append({
            "key": "klub", "label": N_("Klub z największą liczbą posłów dziś"), "short": N_("Klub dziś"), "kind": "club",
            "fill": {n: f"var(--c-{v['key']})" for n, v in dominant.items()}, "value": dominant,
            "legend": [{"fill": f"var(--c-{k})", "name": name, "count": c}
                       for k, (name, c) in sorted(counts.items(), key=lambda kv: (-kv[1][1], kv[1][0]))],
        })
    return out
