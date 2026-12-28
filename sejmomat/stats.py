"""Voting statistics for the stats page (statystyki.html, static/stats.js):
maps of MPs placed by how alike they vote, per half-year and for the term,
club cohesion over time, how often clubs vote alike, and the closest votes.

The maps: for every pair of MPs, the share of the votes both cast (for,
against or abstaining) in which they cast the same; classical
multidimensional scaling turns (1 - that share) ** SPREAD into positions on
a plane, so MPs who vote alike sit close together; that start is then laid out as a
network (_force): each MP is linked to the EDGES MPs they agree with most and
pulled towards them, as in the familiar maps of the US Congress. Each
half-year's map is rotated (or mirrored) to fit the whole term's on the MPs
they share, so blocs keep their place from one map to the next.
"""
import calendar
import math
from collections import Counter, defaultdict

import numpy as np

from .analysis import mp_stats
from .clubs import COALITION, NO_CLUB as NO_CLUB_IDS   # the agreement between coalition and opposition; clubless MPs
from .votes import surplus

MIN_SHARE = 0.25     # an MP on a period's map voted in at least this share of its votes
EDGES = 5            # links drawn from each MP to those they agree with most
CLOSE = 15           # closest votes listed
CODES = ("Y", "N", "A")


def _period(day, whole_term=True):
    """Half-year of a vote; on the term's page its first weeks (2023) go with the first half of 2024."""
    year, month = int(day[:4]), int(day[5:7])
    if whole_term and year == 2023:
        return "2024-1"
    return f"{year}-{1 if month <= 6 else 2}"


def _matrix(votes):
    """(MP ids, one-hot choices [3, votes, mps], each MP's most common club)."""
    ids = sorted({mp for v in votes for b in v["ballots"].values() for k in "YNAX" for mp in b.get(k, [])})
    col = {mp: i for i, mp in enumerate(ids)}
    choice = np.zeros((3, len(votes), len(ids)), dtype=np.float32)
    clubs = defaultdict(Counter)
    for r, v in enumerate(votes):
        for club, b in v["ballots"].items():
            for k in "YNAX":
                for mp in b.get(k, []):
                    clubs[mp][club] += 1
            for c, k in enumerate(CODES):
                for mp in b.get(k, []):
                    choice[c, r, col[mp]] = 1
    return ids, choice, {mp: clubs[mp].most_common(1)[0][0] for mp in ids}


def _agreement(choice):
    """Share of the votes both MPs cast in which they cast the same, and how many both cast."""
    cast = choice.sum(axis=0)
    both = cast.T @ cast
    same = sum(choice[c].T @ choice[c] for c in range(3))
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(both > 0, same / both, 0), both


SPREAD = 0.35   # distance = (1 - agreement) ** SPREAD: blocs agree 98-99% inside and ~35% across, so plain
                # distances shrink each bloc to a point; the power keeps the order and opens them up


def _mds(agree):
    d2 = ((1 - agree) ** SPREAD) ** 2
    n = len(d2)
    j = np.eye(n) - np.ones((n, n)) / n
    b = -0.5 * j @ d2 @ j
    vals, vecs = np.linalg.eigh(b)
    top = np.argsort(vals)[::-1][:2]
    return vecs[:, top] * np.sqrt(np.maximum(vals[top], 0))


def _force(xy, edges, weights, steps=300):
    """Fruchterman-Reingold layout from a start (xy): MPs pull towards those they
    are linked to (by agreement), all push each other apart, and a light pull
    keeps the whole near the centre (blocs with no links between them would
    drift apart otherwise)."""
    n = len(xy)
    pos = (xy - xy.mean(axis=0)) / (xy.std() or 1)
    pos += np.random.default_rng(0).normal(0, 0.01, pos.shape)
    k = 2.0 / np.sqrt(n)
    i, j = np.array([e[0] for e in edges]), np.array([e[1] for e in edges])
    w = np.asarray(weights)
    for step in range(steps):
        temp = 0.1 * (1 - step / steps) + 0.002
        delta = pos[:, None, :] - pos[None, :, :]
        d2 = (delta ** 2).sum(axis=2) + 1e-6
        disp = (delta * (k * k / d2)[:, :, None]).sum(axis=1)
        pull = pos[i] - pos[j]
        dist = np.sqrt((pull ** 2).sum(axis=1))[:, None]
        f = pull * (dist / k) * w[:, None]
        np.add.at(disp, i, -f)
        np.add.at(disp, j, f)
        disp -= pos * 0.6
        length = np.sqrt((disp ** 2).sum(axis=1))[:, None] + 1e-9
        pos += disp / length * np.minimum(length, temp)
    return pos


def _rotation(a, b):
    """Rotation or mirror that best fits a onto b, rows matched (orthogonal Procrustes)."""
    a, b = a - a.mean(axis=0), b - b.mean(axis=0)
    u, _, vt = np.linalg.svd(a.T @ b)
    return u @ vt


def _map(votes, names):
    ids, choice, club = _matrix(votes)
    cast = choice.sum(axis=(0, 1))
    keep = [i for i, n in enumerate(cast) if n >= MIN_SHARE * len(votes)]
    ids = [ids[i] for i in keep]
    agree, _ = _agreement(choice[:, :, keep])
    np.fill_diagonal(agree, 1)
    # each MP's closest (by agreement), each pair once
    order = np.argsort(-agree, axis=1)
    edges = sorted({tuple(sorted((i, int(j)))) for i in range(len(ids)) for j in order[i, 1:EDGES + 1]})
    xy = _force(_mds(agree), edges, [agree[i, j] for i, j in edges])
    side = np.array([club[mp] in COALITION for mp in ids])
    between = agree[np.ix_(side, ~side)].mean() if side.any() and (~side).any() else None
    return {"ids": ids, "xy": xy, "club": [club[mp] for mp in ids], "edges": edges,
            "names": [names.get(mp, f"#{mp}") for mp in ids], "votes": len(votes),
            "between": float(between) if between is not None else None}


def _cohesion(votes):
    """{club: average share of the club's MPs who voted with its majority}, clubs of 3+ voters."""
    shares = defaultdict(list)
    for v in votes:
        for club, b in v["ballots"].items():
            n = [len(b.get(k, [])) for k in CODES]
            if club != "niez." and sum(n) >= 3:
                shares[club].append(max(n) / sum(n))
    return {c: sum(s) / len(s) for c, s in shares.items() if len(s) >= 20}


def _label(key):
    year, half = key.split("-")
    return [f"{'I' if half == '1' else 'II'} poł. {year}", f"{'H1' if half == '1' else 'H2'} {year}"]


def club_agreement(votes):
    """{club: {other: share of the votes in which both had a line and it was the same}}, pairs with 20 such votes or
    more: build.build_clubs' figure, for some of the votes only."""
    both, same = Counter(), Counter()
    for v in votes:
        lines = {club: c["line"] for club, c in v["clubs"].items() if c["line"] and club not in NO_CLUB_IDS}
        for a in lines:
            for b in lines:
                if a != b:
                    both[a, b] += 1
                    same[a, b] += lines[a] == lines[b]
    out = defaultdict(dict)
    for (a, b), n in both.items():
        if n >= 20:
            out[a][b] = same[a, b] / n
    return dict(out)


def _closest(votes):
    """The closest votes and the margins over what was needed, of the votes most MPs took part in (not quorum checks
    or votes nobody cast)."""
    real = [v for v in votes if v["yes"] + v["no"] >= 100]
    return {"close": sorted(real, key=lambda v: (abs(surplus(v) + 0.5), v["date"]))[:CLOSE],
            "margins": sorted(Counter(surplus(v) for v in real).items())}


def compute(sittings, mps, club_rows):
    """The term's figures, and under "years" the same for each calendar year (statystyki/2025.html): the same keys,
    counted from that year's votes alone, with the clubs of that year instead of today's."""
    names = {mp_id: m.get("firstLastName") or f"#{mp_id}" for mp_id, m in mps.items()}
    votes = sorted((v for vs in sittings.values() for v in vs), key=lambda v: (v["date"], v["votingNumber"]))
    by_period = defaultdict(list)
    for v in votes:
        by_period[_period(v["date"])].append(v)

    term = _map(votes, names)
    # on the term's map an MP sitting now wears their present club
    term["club"] = [mps[mp]["club"] if mps.get(mp, {}).get("active") and mps[mp].get("club") else c
                    for mp, c in zip(term["ids"], term["club"])]

    def fitted(some):
        """The map of some of the votes, turned to fit the term's."""
        p = _map(some, names)
        common = [i for i, mp in enumerate(p["ids"]) if mp in term["ids"]]
        ref = np.array([term["xy"][term["ids"].index(p["ids"][i])] for i in common])
        if len(common) >= 3:
            p["xy"] = (p["xy"] - p["xy"][common].mean(axis=0)) @ _rotation(p["xy"][common], ref)
        p["from"], p["to"] = some[0]["date"][:10], some[-1]["date"][:10]
        p["cohesion"] = _cohesion(some)
        return p

    def half_years(periods):
        return [{**fitted(periods[key]), "key": key, "label": _label(key)}
                for key in sorted(periods, key=lambda k: tuple(map(int, k.split("-"))))]

    panels = half_years(by_period)
    years = {}
    for year in sorted({v["date"][:4] for v in votes}):
        mine = [v for v in votes if v["date"][:4] == year]
        halves = defaultdict(list)
        for v in mine:
            halves[_period(v["date"], whole_term=False)].append(v)
        # a half-year the term's page has whole is the same map
        same = {p["key"]: p for p in panels if len(by_period[p["key"]]) == len(halves.get(p["key"], []))}
        rest = {p["key"]: p for p in half_years({k: vs for k, vs in halves.items() if k not in same})}
        years[year] = {"votes": mine, "map": fitted(mine),
                       "panels": [same.get(k) or rest[k] for k in sorted(halves)]}
    term["xy"] = term["xy"] - term["xy"].mean(axis=0)
    # one scale for all maps
    scale = max(float(np.abs(m["xy"]).max()) for m in [term, *panels, *(y["map"] for y in years.values()),
                                                       *(p for y in years.values() for p in y["panels"])]) or 1

    def out(m):
        return {"votes": m["votes"], "between": m["between"],
                "mps": [[mp, round(float(x) / scale, 4), round(float(y) / scale, 4), c, n]
                        for mp, (x, y), c, n in zip(m["ids"], m["xy"], m["club"], m["names"])],
                "edges": m["edges"]}

    def figures(whole, panels, some):
        """What the page and its data file take from a map of the whole period and those of its half-years."""
        return {
            "json": {"term": {**out(whole), "from": some[0]["date"][:10], "to": some[-1]["date"][:10]},
                     "panels": [{**out(p), "key": p["key"], "label": p["label"], "from": p["from"], "to": p["to"]} for p in panels]},
            "panels": [{"key": p["key"], "label": p["label"], "votes": p["votes"], "between": p["between"],
                        "cohesion": p["cohesion"], "mps": len(p["ids"])} for p in panels],
            "term_between": whole["between"], **_closest(some)}

    by_year = {}
    for year, y in years.items():
        size = Counter()   # a club's most MPs at one vote of the year
        for v in y["votes"]:
            for club, b in v["ballots"].items():
                size[club] = max(size[club], sum(len(ids) for ids in b.values()))
        whole = y["map"]["cohesion"]
        by_year[year] = {**figures(y["map"], y["panels"], y["votes"]), "cohesion": whole,
                         "clubs": sorted(whole, key=lambda c: (-size[c], c)), "agreement": club_agreement(y["votes"]),
                         # the term's page counts the votes of 2023 in the first half of 2024
                         "folded": year in ("2023", "2024") and "2023" in years}

    clubs_now = [c for c in club_rows if c["current"] and len(c["members"]) >= 3]
    agreement = {c["id"]: {o["club"]: o["rate"] for o in c["agreement"]} for c in clubs_now}
    return {**figures(term, panels, votes), "clubs": [c["id"] for c in clubs_now], "agreement": agreement, "years": by_year}


def year_rows(sittings, mps, year):
    """MPs' figures from one year's votes, as page() reads them (build._mp_rows' keys): everyone who could vote that
    year, in the club they mostly voted in; "seated" marks those in office now, who have a seat on the plan."""
    mine = {s: [v for v in vs if v["date"][:4] == year] for s, vs in sittings.items()}
    clubs = defaultdict(Counter)
    for vs in mine.values():
        for v in vs:
            for club, b in v["ballots"].items():
                for ids in b.values():
                    for mp in ids:
                        clubs[mp][club] += 1
    rows = []
    for mp, st in mp_stats(mine).items():
        m, n = mps.get(mp) or {}, len(st["rebellions"])
        rows.append({"mp": {"id": mp, "firstLastName": m.get("firstLastName") or f"#{mp}", "active": True,
                            "club": clubs[mp].most_common(1)[0][0], "seated": bool(m.get("active"))},
                     "eligible": st["eligible"], "cast": st["cast"], "turnout": st["cast"] / st["eligible"],
                     "rebel_count": n, "rebel_rate": n / st["with_line"] if st["with_line"] else 0})
    return sorted(rows, key=lambda r: r["mp"]["id"])


# ---- the page's answers and charts (templates/stats.html, the new look of December 2026)

CLOSE_BY = 5          # "na włosku": votes whose result was at most this many votes from the threshold
TURNOUT_BINS = (0, 0.8, 0.9, 0.95, 0.98, 1.0001)   # the hall's five shades of an MP's share of votes cast


def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def _bins(lo, hi, n=5):
    """n equal steps from lo to hi (shares), for the five shades of the agreement triangle."""
    step = (hi - lo) / n
    return [(lo + i * step, lo + (i + 1) * step) for i in range(n)]


def _step(value, bins):
    for i, (a, b) in enumerate(bins):
        if value < b or i == len(bins) - 1:
            return i
    return len(bins) - 1


def page(vs, mp_rows, club_rows, all_votes, year=None):
    """What the stats page shows besides the maps: its six answers' figures, the clubs' cohesion lines, the
    agreement triangle, the MPs' share of votes by club, the margins' histogram and the voting days. Every
    figure is counted from the Sejm's votes; nothing is estimated. With `year`: vs is compute()'s for that year and
    mp_rows are year_rows()."""
    sizes = {c["id"]: len(c["members"]) for c in club_rows}
    order = list(vs["clubs"])   # present clubs of 3+ MPs, largest first (build_clubs' order)
    panels = vs["panels"]

    # cohesion: a line per club over the half-years, one scale for all (floored to whole per cent, even)
    seen = sorted({c for p in panels for c in p["cohesion"]})
    values = [v for p in panels for v in p["cohesion"].values()]
    lo = min(0.88, (int(min(values) * 50) / 50)) if values else 0.88
    lines = []
    for c in order + [c for c in seen if c not in order]:
        pts = [(i, p["cohesion"][c]) for i, p in enumerate(panels) if c in p["cohesion"]]
        if pts:
            lines.append({"club": c, "points": pts, "last": pts[-1][1], "last_label": panels[pts[-1][0]]["label"],
                          "current": c in order})
    last = panels[-1] if panels else None
    last_min = min((last["cohesion"][c] for c in order if c in last["cohesion"]), default=None) if last else None
    last_label = last["label"] if last else None
    if year:   # a year's page gives the whole year's figure, its line the half-years
        whole = vs["cohesion"]
        for ln in lines:
            ln["last"] = whole[ln["club"]]
        last_min, last_label = min(whole.values(), default=None), [f"{year} r.", year]

    # agreement: each pair once, clubs largest first
    pairs = {}
    for i, a in enumerate(order):
        for b in order[:i]:
            v = vs["agreement"].get(a, {}).get(b)
            if v is None:
                v = vs["agreement"].get(b, {}).get(a)
            pairs[(a, b)] = v
    known = [v for v in pairs.values() if v is not None]
    a_lo = int(min(known) * 10) / 10 if known else 0
    a_bins = _bins(a_lo, 1.0)
    triangle = [{"club": a, "cells": [{"club": b, "v": pairs[(a, b)],
                                       "step": None if pairs[(a, b)] is None else _step(pairs[(a, b)], a_bins)}
                                      for b in order[:i]]}
                for i, a in enumerate(order) if i]

    # the MPs in office: share of the votes they could cast, share of their club-line votes against it
    sitting = [r for r in mp_rows if r["mp"].get("active") and r["eligible"]]
    by_club = defaultdict(list)
    for r in sitting:
        by_club[r["mp"].get("club") or "?"].append(r)
    presence = []
    for c in order + sorted(set(by_club) - set(order)):
        rs = by_club.get(c)
        if not rs:
            continue
        t = [r["turnout"] for r in rs]
        lined = c not in NO_CLUB_IDS
        rebel = [r["rebel_rate"] for r in rs] if lined else []
        presence.append({"club": c, "n": len(rs), "turnout": sorted(t), "median": _median(t), "min": min(t), "max": max(t),
                         "rebel": sorted(rebel), "rebel_median": _median(rebel) if rebel else None,
                         "rebelled": sum(1 for r in rs if r["rebel_count"]) if lined else None})
    turnouts = [r["turnout"] for r in sitting]
    t_bins = list(zip(TURNOUT_BINS, TURNOUT_BINS[1:]))
    hall = [[r["mp"]["id"], round(r["turnout"], 4), _step(r["turnout"], t_bins)] for r in sitting
            if r["mp"].get("seated", True)]
    hall_counts = Counter(h[2] for h in hall)

    # the margins: votes most MPs took part in, as the histogram counts them
    real = [v for v in all_votes if v["yes"] + v["no"] >= 100]
    close_n = sum(1 for v in real if abs(surplus(v)) <= CLOSE_BY)

    # voting days, for the summaries' calendar
    days = Counter(v["date"][:10] for v in all_votes)
    day_sitting = {}
    for v in all_votes:
        day_sitting.setdefault(v["date"][:10], v["sitting"])

    presence_d = {"clubs": presence, "median": _median(turnouts), "mps": len(sitting), "hall": hall,
                  "bins": [{"lo": a, "hi": min(b, 1), "n": hall_counts.get(i, 0)} for i, (a, b) in enumerate(t_bins)]}
    presence_d["charts"] = presence_charts(presence_d)
    for ln in lines:
        ln["spark"] = spark(ln["points"], len(panels), lo)
    return {
        "from": all_votes[0]["date"][:10] if all_votes else None, "to": all_votes[-1]["date"][:10] if all_votes else None,
        "votes": len(all_votes), "order": order, "sizes": sizes,
        "cohesion": {"lo": lo, "lines": lines, "last_min": last_min, "last_label": last_label},
        "agreement": {"bins": a_bins, "triangle": triangle, "pairs": len(known),
                      "min": min(known) if known else None, "max": max(known) if known else None},
        "presence": presence_d,
        "close_by": CLOSE_BY, "close_n": close_n, "real": len(real),
        "between": between_chart(vs), "histogram": histogram(vs["margins"]),
        "days": [{"day": d, "votes": n, "sitting": day_sitting[d]} for d, n in sorted(days.items())],
        "months": months(days, day_sitting),
    }


# ---- drawing: the charts are inline SVG made with the page (they show without scripts and follow the theme);
# here only their geometry, in viewBox units. Labels and colours are the template's.

def _scale(lo, hi, a, b):
    return lambda v: a + (v - lo) / ((hi - lo) or 1) * (b - a)


def between_chart(vs, w=360, h=170):
    """The line of "coalition with opposition" over the half-years: points, the y ticks (5-point steps)."""
    ps = [p for p in vs["panels"] if p["between"] is not None]
    if not ps:
        return None
    lo = int(min(p["between"] for p in ps) * 20) / 20
    hi = math.ceil(max(p["between"] for p in ps) * 20 - 1e-9) / 20
    if hi - lo < 0.1:
        hi = lo + 0.1
    left, right, top, bottom = 40, w - 16, 22, h - 26
    x = _scale(0, max(len(ps) - 1, 1), left, right)
    y = _scale(lo, hi, bottom, top)
    ticks = []
    t = lo
    while t <= hi + 1e-9:
        ticks.append({"y": round(y(t), 1), "v": round(t, 2)})
        t += 0.05
    points = [{"x": round(x(i), 1), "y": round(y(p["between"]), 1), "v": p["between"], "key": p["key"], "label": p["label"]}
              for i, p in enumerate(ps)]
    path = " ".join(f"{'M' if i == 0 else 'L'}{p['x']} {p['y']}" for i, p in enumerate(points))
    return {"w": w, "h": h, "left": left, "right": right, "bottom": bottom, "ticks": ticks, "points": points, "path": path}


def spark(points, n, lo, w=220, h=60):
    """A club's cohesion line: [(panel index, value)] over n half-years, the scale lo..100%."""
    x = _scale(0, max(n - 1, 1), 8, w - 8)
    y = _scale(lo, 1.0, h - 6, 6)
    pts = [(round(x(i), 1), round(y(v), 1)) for i, v in points]
    return {"w": w, "h": h, "path": " ".join(f"{'M' if k == 0 else 'L'}{a} {b}" for k, (a, b) in enumerate(pts)),
            "last": pts[-1], "dots": pts,
            "grid": [{"y": round(y(g), 1), "v": g} for g in (lo, 0.9, 1.0) if lo <= g <= 1.0]}


def histogram(margins, lo=-40, hi=40, w=720, h=220):
    """The margins' bars, one per margin lo..hi; those outside are only counted."""
    rows = [(m, n) for m, n in margins if lo <= m <= hi]
    top = max((n for _, n in rows), default=1)
    left, right, pad_top, bottom = 34, w - 6, 26, h - 24
    bw = (right - left) / (hi - lo + 1)
    x = lambda m: left + (m - lo) * bw
    y = _scale(0, top, bottom, pad_top)
    bars = [{"x": round(x(m) + .5, 1), "y": round(y(n), 1), "w": round(max(1, bw - 1), 1), "h": round(bottom - y(n), 1),
             "m": m, "n": n, "passed": m >= 0} for m, n in rows]
    return {"w": w, "h": h, "left": left, "right": right, "bottom": bottom, "top": pad_top, "zero": round(x(0), 1),
            "bars": bars, "yticks": [{"y": round(y(t), 1), "v": t} for t in sorted({0, round(top / 2), top})],
            "xticks": [{"x": round(x(t) + bw / 2, 1), "v": t} for t in (lo, lo // 2, 0, hi // 2, hi)],
            "above": sum(n for m, n in margins if m > hi), "below": sum(n for m, n in margins if m < lo)}


def strip(values, lo, hi, w=600, h=24):
    """An MP per dot along lo..hi (values beyond are drawn at the edge), spread up and down so they do not all
    overlap: the same spread every build (by rank, not at random)."""
    x = _scale(lo, hi, 6, w - 6)
    dots = []
    for i, v in enumerate(sorted(values)):
        off = ((i * 7) % 11 - 5) / 5 * (h / 2 - 4)
        dots.append({"x": round(x(min(max(v, lo), hi)), 1), "y": round(h / 2 + off, 1)})
    return dots, x


def presence_charts(presence):
    """The share of votes cast (50-100%) and of votes against the club's line (0 to a round top), a row per club."""
    rebels = [v for c in presence["clubs"] for v in c["rebel"]]
    r_hi = min(0.2, max(0.05, math.ceil(max(rebels, default=0.05) * 20 - 1e-9) / 20))
    out = {"turnout": {"lo": 0.5, "hi": 1.0, "rows": [], "below": 0}, "rebel": {"lo": 0.0, "hi": r_hi, "rows": [], "above": 0}}
    for c in presence["clubs"]:
        dots, x = strip(c["turnout"], 0.5, 1.0)
        out["turnout"]["rows"].append({"club": c["club"], "n": c["n"], "dots": dots, "median": c["median"],
                                       "mx": round(x(max(c["median"], 0.5)), 1)})
        out["turnout"]["below"] += sum(1 for v in c["turnout"] if v < 0.5)
        if c["rebel"]:
            dots, x = strip(c["rebel"], 0.0, r_hi)
            out["rebel"]["rows"].append({"club": c["club"], "n": c["n"], "dots": dots, "median": c["rebel_median"],
                                         "mx": round(x(min(c["rebel_median"], r_hi)), 1)})
            out["rebel"]["above"] += sum(1 for v in c["rebel"] if v > r_hi)
    for key, step in (("turnout", 0.1), ("rebel", 0.05 if r_hi > 0.1 else 0.025)):
        d = out[key]
        x = _scale(d["lo"], d["hi"], 6, 594)
        ticks, t = [], d["lo"]
        while t <= d["hi"] + 1e-9:
            ticks.append({"x": round(x(t), 1), "v": round(t, 3)})
            t += step
        d["ticks"] = ticks
    return out


DAY_SHADES = (20, 60, 120)   # a voting day's shade on the calendar: under 20 votes, under 60, under 120, more


def months(days, day_sitting):
    """The calendar of voting days, newest month first: each month's weeks (Monday first), a cell per day with
    its votes, shade and sitting (None before the 1st and after the last)."""
    if not days:
        return []
    first, last = min(days), max(days)
    y, m = int(first[:4]), int(first[5:7])
    out = []
    while (y, m) <= (int(last[:4]), int(last[5:7])):
        weeks = []
        for week in calendar.Calendar(0).monthdayscalendar(y, m):
            row = []
            for d in week:
                if not d:
                    row.append(None)
                    continue
                iso = f"{y:04d}-{m:02d}-{d:02d}"
                n = days.get(iso, 0)
                row.append({"d": d, "day": iso, "votes": n, "sitting": day_sitting.get(iso),
                            "shade": sum(1 for t in DAY_SHADES if n >= t) if n else None})
            weeks.append(row)
        out.append({"year": y, "month": m, "weeks": weeks, "days": sum(1 for w in weeks for c in w if c and c["votes"])})
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out[::-1]
