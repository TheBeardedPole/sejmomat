"""Moves between clubs during the term: every move, and the flows from the club each sitting MP started the term in
to the club they are in now, laid out as bands (a Sankey diagram) for kluby.html, klub/<slug>.html and przejscia.html
(templates/_transfers.html, static/transfers.js).

A move is the first vote an MP cast under another club (the club recorded with each ballot, sejmomat/build.py
_club_history). A whole club taking a new id (Polska2050-TD -> Polska2050) is a rename, not a move. The bands hold only
the MPs in office today, from their first club to today's; clubs passed through on the way are left out, so an MP who
went from PiS to Republikanie and back is in the PiS -> PiS band (marked as one who moved). MPs whose mandate ended are
in the list of moves, not in the bands.
"""
from collections import Counter, defaultdict
from datetime import date

from .clubs import order as club_order

WIDTH = 640                  # the drawing's width; the page scales it
NODE_W = 8                   # a club's bar
LABEL_W = 132                # room for the labels beside the bars
GAP = 10                     # between two clubs on one side
LABEL_H = 15                 # a club's room on its side at least, so that the labels of small clubs do not overlap
TARGET_H = 460               # the taller side's height without gaps, the whole Sejm
MIN_UNIT, MAX_UNIT = 0.8, 6  # px per MP



def moves(mp_rows):
    """Every move of the term, oldest first: {"mp", "name", "active", "from", "to", "date"}; date is the first vote under
    the new club. An MP in office whose club now (the Sejm's API) differs from the club of their last vote has moved
    without voting since: date None."""
    out = []
    for r in mp_rows:
        h = r["history"]
        for a, b in zip(h, h[1:]):
            if not b.get("rename"):
                out.append({"mp": r["mp"]["id"], "name": r["mp"]["firstLastName"], "active": bool(r["mp"].get("active")),
                            "from": a["club"], "to": b["club"], "date": b["from"][:10]})
        now = r["mp"].get("club")
        if h and r["mp"].get("active") and now and now != "?" and now != h[-1]["club"]:
            out.append({"mp": r["mp"]["id"], "name": r["mp"]["firstLastName"], "active": True,
                        "from": h[-1]["club"], "to": now, "date": None})
    out.sort(key=lambda m: (m["date"] or "9999", m["name"]))
    return out


def _ends(r):
    """(the club an MP began the term in, the club they are in now) for an MP in office, or None."""
    h = r["history"]
    if not h or not r["mp"].get("active"):
        return None
    now = r["mp"].get("club")
    return h[0]["club"], now if now and now != "?" else h[-1]["club"]


def _aliases(renames):
    """club id -> the id it was renamed to in the end (Polska2050-TD -> Polska2050), for matching a club's page."""
    to = dict(renames)
    out = {}
    for old in to:
        new, seen = to[old], {old}
        while new in to and new not in seen:
            seen.add(new)
            new = to[new]
        out[old] = new
    return out


def flows(mp_rows, renames=(), focus=None):
    """The bands, laid out: {"width", "height", "nodes", "bands", ...} (see layout), for every MP in office, or only
    those whose first or present club is `focus` (or a club renamed to it)."""
    by_move = defaultdict(list)
    for m in moves(mp_rows):
        by_move[m["mp"]].append(m)
    alias = _aliases(renames)
    pairs = defaultdict(list)
    for r in mp_rows:
        ends = _ends(r)
        if not ends:
            continue
        if focus and focus not in {ends[0], ends[1], alias.get(ends[0]), alias.get(ends[1])}:
            continue
        pairs[ends].append(r)
    return layout(pairs, by_move, alias)


def layout(pairs, by_move, alias=None):
    """Bars for the clubs on each side (left: the term's start, right: now), each as tall as its MPs, and a band per
    (start, now) pair joining them, ordered so that bands cross as little as the clubs' order allows."""
    alias = alias or {}
    left, right = defaultdict(int), defaultdict(int)
    for (a, b), rs in pairs.items():
        left[a] += len(rs)
        right[b] += len(rs)
    if not pairs:
        return None
    tallest = max(sum(left.values()), sum(right.values()))
    unit = min(MAX_UNIT, max(MIN_UNIT, TARGET_H / tallest))
    x0, x1 = LABEL_W, WIDTH - LABEL_W

    def column(counts, x):
        nodes, y = {}, 0.0
        for club in sorted(counts, key=club_order):
            h = counts[club] * unit
            nodes[club] = {"club": club, "n": counts[club], "x": x, "y": round(y, 1), "h": round(h, 1)}
            y += max(h, LABEL_H) + GAP
        return nodes, y - GAP

    lnodes, lh = column(left, x0 - NODE_W)
    rnodes, rh = column(right, x1)
    height = max(lh, rh)
    # centre the shorter side
    for nodes, h in ((lnodes, lh), (rnodes, rh)):
        for n in nodes.values():
            n["y"] = round(n["y"] + (height - h) / 2, 1)

    out_y = {c: n["y"] for c, n in lnodes.items()}
    in_y = {c: n["y"] for c, n in rnodes.items()}
    bands = []
    # within a club's bar the bands go in the order of the clubs at their other end
    for a, b in sorted(pairs, key=lambda p: (club_order(p[0]), club_order(p[1]))):
        rs = pairs[(a, b)]
        bands.append({"from": a, "to": b, "rs": rs})
    for band in sorted(bands, key=lambda x: (club_order(x["from"]), club_order(x["to"]))):
        h = len(band["rs"]) * unit
        band["y0"] = out_y[band["from"]]
        out_y[band["from"]] += h
        band["h"] = h
    for band in sorted(bands, key=lambda x: (club_order(x["to"]), club_order(x["from"]))):
        band["y1"] = in_y[band["to"]]
        in_y[band["to"]] += band["h"]

    result = []
    for i, band in enumerate(bands):
        a, b, h = band["from"], band["to"], band["h"]
        ya, yb = band["y0"], band["y1"]
        mid = (x0 + x1) / 2
        d = (f"M{x0} {ya:.1f}C{mid} {ya:.1f} {mid} {yb:.1f} {x1} {yb:.1f}"
             f"L{x1} {yb + h:.1f}C{mid} {yb + h:.1f} {mid} {ya + h:.1f} {x0} {ya + h:.1f}Z")
        # the band's middle line, for the figures drawn along it (static/transfers.js)
        line = f"M{x0} {ya + h / 2:.1f}C{mid} {ya + h / 2:.1f} {mid} {yb + h / 2:.1f} {x1} {yb + h / 2:.1f}"
        people = []
        for r in sorted(band["rs"], key=lambda r: r["mp"]["firstLastName"].split()[-1]):
            ms = by_move.get(r["mp"]["id"], [])
            people.append({"id": r["mp"]["id"], "name": r["mp"]["firstLastName"],
                           "moves": [[m["from"], m["to"], m["date"]] for m in ms]})
        moved = [p for p in people if p["moves"]]
        # a band "stays" when it ends in the club it began in, or in the club that one was renamed (Polska2050-TD ->
        # Polska2050); its people are only those who left and came back
        same = a == b or alias.get(a) == b
        result.append({"i": i, "from": a, "to": b, "n": len(people), "d": d, "line": line, "same": same,
                       "moved": len(moved), "people": moved})
    nodes = [dict(n, side="from") for n in lnodes.values()] + [dict(n, side="to") for n in rnodes.values()]
    return {"width": WIDTH, "height": round(height, 1), "nodes": nodes, "bands": result, "unit": unit,
            "x0": x0, "x1": x1, "mps": sum(len(rs) for rs in pairs.values())}


def summary(mp_rows):
    """The figures the pages state: moves and MPs who moved in the term, the MPs the bands cover (in office) and
    those left out (mandate ended), and of these how many had moved."""
    ms = moves(mp_rows)
    movers = {m["mp"] for m in ms}
    active = [r for r in mp_rows if r["mp"].get("active") and r["history"]]
    gone = [r for r in mp_rows if not r["mp"].get("active")]
    first = min((r["history"][0]["from"] for r in mp_rows if r["history"]), default=None)
    last = max((r["history"][-1]["to"] for r in mp_rows if r["history"]), default=None)
    return {"moves": len(ms), "movers": len(movers),
            "in_office": len(active), "moved_in_office": sum(1 for r in active if r["mp"]["id"] in movers),
            "gone": len(gone), "gone_moved": sum(1 for r in gone if r["mp"]["id"] in movers),
            "first": first and first[:10], "last": last and last[:10],
            "directions": len({(m["from"], m["to"]) for m in ms})}


def club_counts(mp_rows, club):
    """(left the club, joined it) during the term: moves, not MPs."""
    ms = moves(mp_rows)
    return sum(1 for m in ms if m["from"] == club), sum(1 for m in ms if m["to"] == club)




# ---------------------------------------------------------------- views added in the second round of the series
# (ux/wybory/sejmomat-przejscia-ux2): the bands through time, the moves as waves, the clubs' balance, the matrix of
# directions, the longest paths, the figures at the top and the hall's two-colour seats.

def _final(club, alias):
    """A club under the id it ended up with (Polska2050-TD -> Polska2050)."""
    return alias.get(club, club)


def _state(r, iso, alias):
    """(club, moved) of an MP in office on a day (None: the term's start; "9999": now): the club of their last vote
    up to that day, and whether they had moved by then (a rename is not a move)."""
    h = r["history"]
    if iso is None:
        return _final(h[0]["club"], alias), False
    club, moved = _final(h[0]["club"], alias), False
    for e in h[1:]:
        if iso != "9999" and e["from"][:10] > iso:
            break
        club = _final(e["club"], alias)
        moved = moved or not e.get("rename")
    if iso == "9999":
        now = r["mp"].get("club")
        if now and now != "?" and _final(now, alias) != club:   # moved since the last vote: the API's club now
            club, moved = _final(now, alias), True
    return club, moved


def alluvial(mp_rows, renames, dates, width=1000, height=440, label_w=118, node_w=0, gap=2, equal=False):
    """The MPs in office as flows between the clubs on the given days, a band for each (club, moved so far) to
    (club, moved so far): the ones who have not moved pale, those who have kept their own colour after they moved, so
    that a club's newcomers stay visible. `dates`: a list of ISO days, None first (the term's start) and "9999" last
    (now). Columns are spaced by time (`equal` False: a move sits at its own day) or evenly.
    Returns {"width", "height", "cols": [{"x", "date", "nodes": [{club, moved, n, y, h}]}], "bands": [{"from",
    "to", "moved_a", "moved_b", "n", "d", "col"}], "left": [...], "right": [...], "ticks": [(x, "2025")]} or None."""
    alias = _aliases(renames)
    rows = [r for r in mp_rows if r["history"] and r["mp"].get("active")]
    if not rows:
        return None
    states = [[_state(r, d, alias) for d in dates] for r in rows]
    real = [d for d in dates if d and d != "9999"]
    first = min((r["history"][0]["from"][:10] for r in rows))
    last = max(real) if real else first
    d0, d1 = date.fromisoformat(first), date.fromisoformat(last)
    span = max((d1 - d0).days + 25, 1)
    x_a, x_b = label_w, width - label_w
    xs = []
    for i, d in enumerate(dates):
        if equal:
            xs.append(x_a + (x_b - x_a) * i / (len(dates) - 1))
        elif d is None:
            xs.append(x_a)
        elif d == "9999":
            xs.append(x_b)
        else:
            xs.append(x_a + (x_b - x_a) * (date.fromisoformat(d) - d0).days / span)
    n_cols = len(dates)
    counts = []   # per column: (club, moved) -> n
    for ci in range(n_cols):
        c = Counter(st[ci] for st in states)
        counts.append(c)
    unit = (height - 14 * gap) / max(sum(c.values()) for c in counts)
    layout, heights = [], []
    for c in counts:
        y, nodes = 0.0, {}
        for key in sorted(c, key=lambda k: (club_order(k[0]), k[1])):
            h = c[key] * unit
            nodes[key] = {"y": y, "h": h, "n": c[key]}
            y += h + (gap if key[1] else 0.4)
        layout.append(nodes)
        heights.append(y)
    total = max(heights)
    for nodes, hh in zip(layout, heights):
        for nd in nodes.values():
            nd["y"] += (total - hh) / 2
    bands = []
    for ci in range(n_cols - 1):
        flow = Counter((st[ci], st[ci + 1]) for st in states)
        outy = {k: nd["y"] for k, nd in layout[ci].items()}
        iny = {k: nd["y"] for k, nd in layout[ci + 1].items()}
        res = {}
        for (a, b), n in sorted(flow.items(), key=lambda t: (club_order(t[0][0][0]), t[0][0][1], club_order(t[0][1][0]), t[0][1][1])):
            res[(a, b)] = {"y0": outy[a], "n": n}
            outy[a] += n * unit
        for (a, b), n in sorted(flow.items(), key=lambda t: (club_order(t[0][1][0]), t[0][1][1], club_order(t[0][0][0]), t[0][0][1])):
            res[(a, b)]["y1"] = iny[b]
            iny[b] += n * unit
        x0, x1 = xs[ci] + node_w, xs[ci + 1]
        if x1 - x0 < 0.05:
            continue
        run = min(14.0, (x1 - x0) / 2) if not equal else (x1 - x0) / 2
        for (a, b), r in res.items():
            h = max(r["n"] * unit, 0.4)
            ya, yb = r["y0"], r["y1"]
            c1 = x1 - run if not equal else (x0 + x1) / 2
            d = (f"M{x0:.1f} {ya:.1f}C{c1:.1f} {ya:.1f} {c1:.1f} {yb:.1f} {x1:.1f} {yb:.1f}L{x1:.1f} {yb + h:.1f}"
                 f"C{c1:.1f} {yb + h:.1f} {c1:.1f} {ya + h:.1f} {x0:.1f} {ya + h:.1f}Z")
            bands.append({"from": a[0], "to": b[0], "moved_a": a[1], "moved_b": b[1], "n": r["n"], "d": d, "col": ci,
                          "date": dates[ci + 1], "crossing": a[0] != b[0]})
    def ends(ci):
        """Labels for the clubs at one end (a club's name and size at the middle of its bars, pushed apart so that
        the small ones do not overlap) and a bar per node."""
        agg = Counter()
        for (club, _m), n in counts[ci].items():
            agg[club] += n
        labels = []
        for club in sorted(agg, key=club_order):
            sub = [nd for (c, m), nd in layout[ci].items() if c == club]
            top, bottom = min(nd["y"] for nd in sub), max(nd["y"] + nd["h"] for nd in sub)
            labels.append({"club": club, "n": agg[club], "y": round((top + bottom) / 2, 1)})
        prev = -99.0
        for it in labels:
            it["ly"] = round(max(it["y"], prev + LABEL_H), 1)
            prev = it["ly"]
        bars = [{"club": c, "moved": m, "y": round(nd["y"], 1), "h": round(max(nd["h"], 0.8), 1)} for (c, m), nd in layout[ci].items()]
        return {"labels": labels, "bars": bars}
    ticks = []
    if not equal:
        for year in range(d0.year + 1, d1.year + 1):
            ticks.append((round(x_a + (x_b - x_a) * (date(year, 1, 1) - d0).days / span, 1), str(year)))
    left, right = ends(0), ends(n_cols - 1)
    low = max(it["ly"] for side in (left, right) for it in side["labels"])
    return {"width": width, "height": round(max(total, low + 8), 1), "xs": [round(x, 1) for x in xs], "bands": bands,
            "left": left, "right": right, "ticks": ticks, "label_w": label_w, "equal": equal,
            "dates": dates, "unit": unit}


STAGES = [None, "2024-12-31", "2025-12-31", "2026-06-30", "9999"]   # the five stops of the evenly spaced bands


def time_dates(mp_rows):
    """Every day an MP moved, between the start and now: a column of the time-true bands for each."""
    days = sorted({m["date"] for m in moves(mp_rows) if m["date"]})
    return [None] + days + ["9999"]


def waves(mp_rows):
    """The moves grouped by day and direction, newest first: {"date", "from", "to", "mps": [{id, name, active}],
    "gap": months of calm before it in the list (towards the next older one) or 0}."""
    groups = defaultdict(list)
    for m in moves(mp_rows):
        groups[(m["date"], m["from"], m["to"])].append({"id": m["mp"], "name": m["name"], "active": m["active"]})
    out = [{"date": d, "from": a, "to": b, "mps": sorted(ps, key=lambda p: p["name"].split()[-1])}
           for (d, a, b), ps in sorted(groups.items(), key=lambda kv: (kv[0][0] or "9999", kv[0][1], kv[0][2]), reverse=True)]
    for w, older in zip(out, out[1:]):
        w["gap"] = 0
        if w["date"] and older["date"]:
            days = (date.fromisoformat(w["date"]) - date.fromisoformat(older["date"])).days
            w["gap"] = round(days / 30.4) if days > 40 else 0
    if out:
        out[-1]["gap"] = 0
    return out


def balance(mp_rows, renames):
    """Per club: MPs in office at the term's start and now, and the moves out of it and into it (renames left out)."""
    alias = _aliases(renames)
    rows = [r for r in mp_rows if r["history"] and r["mp"].get("active")]
    start = Counter(_state(r, None, alias)[0] for r in rows)
    now = Counter(_state(r, "9999", alias)[0] for r in rows)
    out, into = Counter(), Counter()
    for m in moves(mp_rows):
        out[_final(m["from"], alias)] += 1
        into[_final(m["to"], alias)] += 1
    clubs = sorted(set(start) | set(now) | set(out) | set(into), key=club_order)
    return [{"club": c, "start": start[c], "now": now[c], "out": out[c], "in": into[c], "diff": now[c] - start[c]} for c in clubs]


def matrix(mp_rows, renames):
    """The moves counted by (from, to), renames left out: {"clubs": [...], "cells": {(a, b): n}, "out": {club: n},
    "in": {club: n}, "max"}."""
    alias = _aliases(renames)
    cells = Counter()
    for m in moves(mp_rows):
        cells[(_final(m["from"], alias), _final(m["to"], alias))] += 1
    cells = Counter({k: n for k, n in cells.items() if k[0] != k[1]})
    clubs = sorted({c for k in cells for c in k}, key=club_order)
    return {"clubs": clubs, "cells": dict(cells), "out": {c: sum(n for (a, _), n in cells.items() if a == c) for c in clubs},
            "in": {c: sum(n for (_, b), n in cells.items() if b == c) for c in clubs}, "max": max(cells.values(), default=1)}


def paths(mp_rows, renames, k=3):
    """The MPs in office with most moves: {"id", "name", "steps": [(club, day or None)]} from their first club."""
    alias = _aliases(renames)
    by_mp = defaultdict(list)
    for m in moves(mp_rows):
        by_mp[m["mp"]].append(m)
    out = []
    for mp, ms in by_mp.items():
        if len(ms) < 2 or not ms[0]["active"]:
            continue
        out.append({"id": mp, "name": ms[0]["name"], "start": _final(ms[0]["from"], alias),
                    "steps": [(_final(m["to"], alias), m["date"]) for m in ms]})
    out.sort(key=lambda p: (-len(p["steps"]), p["name"]))
    return out[:k]


def facts(mp_rows, renames):
    """The figures of the tiles and records at the top of the page, all counted from the moves."""
    ws = waves(mp_rows)
    big = max(ws, key=lambda w: (len(w["mps"]), w["date"] or ""), default=None)
    bal = balance(mp_rows, renames)
    per_mp = Counter(m["mp"] for m in moves(mp_rows))
    top_mp = max(per_mp.items(), key=lambda kv: kv[1], default=None)
    name = next((m["name"] for m in moves(mp_rows) if top_mp and m["mp"] == top_mp[0]), None)
    most_out = max(bal, key=lambda b: b["out"], default=None)
    most_in = max(bal, key=lambda b: b["in"], default=None)
    return {"wave": big and {"date": big["date"], "from": big["from"], "to": big["to"], "n": len(big["mps"])},
            "most_moves": top_mp and {"id": top_mp[0], "name": name, "n": top_mp[1]},
            "most_out": most_out and {"club": most_out["club"], "n": most_out["out"]},
            "most_in": most_in and {"club": most_in["club"], "n": most_in["in"]}}


def seats(mp_rows, renames):
    """MP id -> [club at the term's start, club now] for every MP in office who moved: the two-colour seats of the hall."""
    alias = _aliases(renames)
    movers = {m["mp"] for m in moves(mp_rows)}
    out = {}
    for r in mp_rows:
        if r["mp"]["id"] in movers and r["history"] and r["mp"].get("active"):
            out[r["mp"]["id"]] = [_state(r, None, alias)[0], _state(r, "9999", alias)[0]]
    return out
