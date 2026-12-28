"""What the new MP and club pages add to the rows the build makes (templates/mp.html, club.html, the ux series
sejmomat-posel-ux and sejmomat-klub-ux): figures against the Sejm's and the club's median, the latest activity, each
sitting's club, the club's last vote on a whole law, the files the comparison of two MPs or two clubs loads
(static/versus.js) and the RSS feeds of MPs and clubs (static files under kanal/, sejmomat/feeds.py).

Everything here is read from the votes, the club history and the questions the build has already gathered."""
from collections import Counter
from statistics import median

from . import feeds
from .clubs import NO_CLUB, label as club_label
from .kompas import female
from .refs import prints_in_title
from .short_names import short_name
from .votes import LABEL as VOTE_LABEL, LINE_LABEL, url as vote_url

RECENT = 12          # entries in an MP's "Ostatnio" tab


def benchmarks(mp_rows, club_rows):
    """Adds r["bench"]: the median MP of the term and of the MP's club (its present members) for turnout and the
    share of breaks of the club line, and the range over the term's MPs, for the scale under each figure."""
    rows = [r for r in mp_rows if r["eligible"]]
    if not rows:
        return
    sejm = {k: median(r[k] for r in rows) for k in ("turnout", "rebel_rate")}
    span = {k: (min(r[k] for r in rows), max(r[k] for r in rows)) for k in ("turnout", "rebel_rate")}
    clubs = {}
    for c in club_rows:
        members = [r for r in c["members"] if r["eligible"]]
        if members:
            clubs[c["id"]] = {k: median(r[k] for r in members) for k in ("turnout", "rebel_rate")}
    for r in mp_rows:
        club = r["mp"].get("club")
        r["female"] = female(r["mp"]["firstLastName"])
        r["bench"] = {"sejm": sejm, "span": span, "n": len(rows),
                      "club": clubs.get(club) if r["mp"].get("active") and club not in NO_CLUB else None}


def _club_on(history, day):
    """The club of an MP's vote on a day (the history entry around it, else the last before it)."""
    last = None
    for h in history:
        if h["from"][:10] <= day:
            last = h
        if h["from"][:10] <= day <= h["to"][:10]:
            return h["club"]
    return last and last["club"]


def recent(mp_rows, sittings, by_id):
    """Adds to each MP row: each sitting's club (r["sittings"][i]["club"], for the figures' colour) and its days, and
    r["recent"]: the latest sittings (with that sitting's breaks of the club line) and questions, newest first."""
    for r in mp_rows:
        h = r["history"]
        rebels = {}
        for s, n, code, line, club in r["rebellions"]:
            rebels.setdefault(s, []).append({"v": by_id[(s, n)], "code": code, "line": line, "club": club})
        items = []
        for x in r["sittings"]:
            vs = sittings[x["sitting"]]
            x["first"], x["last"] = vs[0]["date"][:10], vs[-1]["date"][:10]
            x["club"] = _club_on(h, x["first"]) if h else r["mp"].get("club")
            items.append({"kind": "sitting", "date": x["last"], "x": x,
                          "rebels": sorted(rebels.get(x["sitting"], []), key=lambda e: e["v"]["votingNumber"])})
        for q in r["questions"][:RECENT]:
            if q["date"]:
                items.append({"kind": "question", "date": q["date"], "q": q})
        items.sort(key=lambda e: (e["date"], e["kind"] == "sitting"), reverse=True)
        r["recent"] = items[:RECENT]


def club_extras(club_rows, mp_rows, all_votes):
    """Adds to each club row: its last vote on a whole law ("last_whole": the vote and the club's ballots, for the hall),
    and the ten MPs with most breaks of the club line while in it ("rebels_top": (MP row, breaks))."""
    last_whole = {}
    for v in all_votes:   # oldest first: the last one wins
        if "całością" in (v.get("topic") or "").lower():
            for club in v["ballots"]:
                last_whole[club] = v
    breaks = {}
    for r in mp_rows:
        for s, n, code, line, club in r["rebellions"]:
            breaks.setdefault(club, Counter())[r["mp"]["id"]] += 1
    by_id = {r["mp"]["id"]: r for r in mp_rows}
    for c in club_rows:
        v = last_whole.get(c["id"])
        c["last_whole"] = v and {"v": v, "ballots": {code: ids for code, ids in v["ballots"][c["id"]].items()}}
        c["rebels_top"] = [(by_id[mp], n) for mp, n in (breaks.get(c["id"]) or Counter()).most_common(10)]


# ---- the comparison of two MPs or two clubs (static/versus.js)

def versus_files(all_votes, mp_rows, club_rows, substantive=None):
    """{path under dane/: data}: the list of votes (one line each, in order), each MP's ballot in every vote as one
    letter (Y, N, A, X; "." when not an MP then), each club's line (Y, N, A; "s" split; "." no line or not there).

    A line of the list is [sitting, number, day, short name, agenda, 1 if the vote passed else 0, 1 if it is a
    substantive vote, the prints its title cites ("druk 3235"), the law or motion named]; the last three come from
    `substantive` ({"S-N": name}, sejmomat/kompas.py substantive_labels). The comparison reads the first five, the
    search on an MP's page (static/mpsearch.js) all of them."""
    substantive = substantive or {}
    index = [[v["sitting"], v["votingNumber"], v["date"][:10], short_name(v.get("topic") or v.get("agenda") or "", v.get("senate")),
              (v.get("agenda") or "")[:110], int(v.get("outcome_class") == "adopted"),
              int(f"{v['sitting']}-{v['votingNumber']}" in substantive),
              " ".join(f"druk {n}" for n in prints_in_title(v.get("title"))),
              substantive.get(f"{v['sitting']}-{v['votingNumber']}", "")] for v in all_votes]
    codes = {r["mp"]["id"]: ["."] * len(all_votes) for r in mp_rows}
    lines = {c["id"]: ["."] * len(all_votes) for c in club_rows}
    for i, v in enumerate(all_votes):
        for club, groups in v["ballots"].items():
            for code, ids in groups.items():
                for mp in ids:
                    if mp in codes:
                        codes[mp][i] = code
        for club, c in v["clubs"].items():
            if club in lines:
                lines[club][i] = c["line"] or ("s" if c["Y"] + c["N"] + c["A"] else ".")
    out = {"glosowania-indeks.json": index,
           "linie-klubow.json": {club: "".join(x) for club, x in lines.items()}}
    for mp, x in codes.items():
        out[f"glosy-posla/{mp}.json"] = "".join(x)
    out.update(search_files(all_votes, mp_rows))
    return out


def search_files(all_votes, mp_rows):
    """{"szukaj-posla/<id>.json": {"c": clubs, "k": ..., "l": ...}}: what the search on an MP's page needs besides the
    ballots (glosy-posla/<id>.json) and the list of votes: for every vote in the list's order, one character each,
    the MP's club then (an index into "c", base 36; "." when not an MP then) and that club's line ("l": Y, N, A;
    "s" split; "." none), so a vote against the line (a ballot Y, N or A unlike a line Y, N or A) is read as the
    page counts it (sejmomat/analysis.py mp_stats)."""
    ids = {r["mp"]["id"] for r in mp_rows}
    clubs = {mp: [] for mp in ids}
    k = {mp: ["."] * len(all_votes) for mp in ids}
    line = {mp: ["."] * len(all_votes) for mp in ids}
    for i, v in enumerate(all_votes):
        for club, groups in v["ballots"].items():
            c = v["clubs"][club]
            mark = c["line"] or ("s" if c["Y"] + c["N"] + c["A"] else ".")
            for mp in (m for ids_ in groups.values() for m in ids_):
                if mp in ids:
                    if club not in clubs[mp]:
                        clubs[mp].append(club)
                    k[mp][i] = _BASE36[clubs[mp].index(club)]
                    line[mp][i] = mark
    return {f"szukaj-posla/{mp}.json": {"c": clubs[mp], "k": "".join(k[mp]), "l": "".join(line[mp])} for mp in sorted(ids)}


_BASE36 = "0123456789abcdefghijklmnopqrstuvwxyz"


# ---- RSS feeds of MPs and clubs (kanal/posel/<id>.xml, kanal/klub/<slug>.xml), written by sejmomat/feeds.py

def _counts(x, a_label):
    return f"za: {x['Y']}, przeciw: {x['N']}, {a_label}: {x['A']}"


def mp_items(r, sittings):
    """An MP's feed items (sejmomat/feeds.py): each sitting's votes, each vote against the club's line, each question."""
    mp = r["mp"]
    page = f"posel/{mp['id']}.html"
    items = []
    for x in r["sittings"]:
        vs = sittings[x["sitting"]]
        items.append({"title": f"{x['sitting']}. posiedzenie Sejmu: {x['total']} głosowań",
                      "link": f"{page}#posiedzenie-{x['sitting']}", "guid": f"posel-{mp['id']}-posiedzenie-{x['sitting']}",
                      "date": vs[-1]["date"],
                      "description": f"{mp['firstLastName']}: {_counts(x, 'wstrzymała się' if r.get('female') else 'wstrzymał się')}, "
                                     f"nie głosował{'a' if r.get('female') else ''}: {x['X']}; inaczej niż klub: {x['rebel']}."})
    for s, n, code, line, club in r["rebellions"]:
        v = next((v for v in sittings[s] if v["votingNumber"] == n), None)
        if v:
            items.append({"title": f"Inaczej niż klub: {short_name(v.get('topic') or '', v.get('senate'))}",
                          "link": vote_url(v, ""), "guid": f"posel-{mp['id']}-wylamanie-{s}-{n}", "date": v["date"],
                          "description": f"{v.get('agenda') or ''} Głos: {VOTE_LABEL[code]}; linia klubu {club_label(club)}: {LINE_LABEL[line]}."})
    for q in r["questions"]:
        if q["date"]:
            kind = "Interpelacja" if q["kind"] == "int" else "Zapytanie"
            items.append({"title": f"{kind} nr {q['num']}: {q['title']}", "link": q["web"], "guid": f"pytanie-{q['kind']}-{q['num']}",
                          "date": q["date"], "description": f"Do: {', '.join(q['to'])}."})
    return items


def club_items(c, sittings):
    """A club's feed items: its line at each sitting and each vote that split it."""
    page = f"klub/{c['slug']}.html"
    items = []
    for x in c["sittings"]:
        vs = sittings[x["sitting"]]
        items.append({"title": f"{x['sitting']}. posiedzenie Sejmu: {x['votes']} głosowań",
                      "link": f"{page}#posiedzenie-{x['sitting']}", "guid": f"klub-{c['slug']}-posiedzenie-{x['sitting']}",
                      "date": vs[-1]["date"],
                      "description": f"Linia klubu {club_label(c['id'])}: {_counts(x, 'wstrzymał się')}, podzielony: {x['split']}; "
                                     f"głosy posłów inne niż linia: {x['rebels']}."})
    for v in c["split"]:
        cc = v["clubs"][c["id"]]
        items.append({"title": f"Klub podzielony: {short_name(v.get('topic') or '', v.get('senate'))}",
                      "link": vote_url(v, ""), "guid": f"klub-{c['slug']}-podzial-{v['sitting']}-{v['votingNumber']}",
                      "date": v["date"], "description": f"{v.get('agenda') or ''} Posłowie klubu: za {cc['Y']}, przeciw {cc['N']}, wstrzymało się {cc['A']}."})
    return items


def write_feeds(site, ctx, site_url):
    """Every MP's and club's feed under `site` (the build's folder), with addresses on `site_url`."""
    for r in ctx["mp_rows"]:
        mp = r["mp"]
        path = f"kanal/posel/{mp['id']}.xml"
        feeds.rss(site / path, f"{mp['firstLastName']}: głosowania i interpelacje · Sejmomat", f"posel/{mp['id']}.html",
                  f"Nowe głosowania, głosy inne niż linia klubu oraz interpelacje i zapytania: {mp['firstLastName']}.",
                  mp_items(r, ctx["sittings"]), site_url, path)
    for c in ctx["club_rows"]:
        path = f"kanal/klub/{c['slug']}.xml"
        feeds.rss(site / path, f"{c['name']}: głosowania · Sejmomat", f"klub/{c['slug']}.html",
                  f"Linia klubu {club_label(c['id'])} na kolejnych posiedzeniach i głosowania, w których klub się podzielił.",
                  club_items(c, ctx["sittings"]), site_url, path)
