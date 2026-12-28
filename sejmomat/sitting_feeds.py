"""The sittings as a calendar and a feed, written by the build through sejmomat/feeds.py (static files):

- ``kalendarz/posiedzenia.ics``: every sitting of the term in the Sejm's calendar, past, under way and planned, an
  all-day event per sitting day, for a phone's or a desk's calendar to subscribe to;
- ``kanal/posiedzenia.xml``: the latest sittings with their figures (votes, laws passed) and the next one with its
  agenda, item by item (the law each is about, its prints linked); a changed agenda is a new item for readers.

Both are in Polish, as the Sejm's titles are, and link the Polish pages. Everything comes from data/proceedings.json
(the Sejm's calendar, through sejmomat/store.py) and the votes the build already has.
"""
import hashlib
import json
import re
from datetime import date, datetime, timedelta

from . import agenda, feeds
from .config import TERM

ICS_PATH = "kalendarz/posiedzenia.ics"
RSS_PATH = "kanal/posiedzenia.xml"
RSS_ITEMS = 20
LOCATION = "Sejm RP, ul. Wiejska 4/6/8, Warszawa"
MONTHS = ("stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia", "września",
          "października", "listopada", "grudnia")


def calendar_sittings(stored=None):
    """[{number (0: planned, not numbered yet), dates}] of the Sejm's own sittings, by first day; joint sittings
    with the Senate and ceremonies (number 0 and not "Planowane Posiedzenie…") are left out."""
    out = []
    for p in stored if stored is not None else agenda._stored():
        title = p.get("title") or ""
        if not p.get("dates") or not (p.get("number") or title.startswith("Planowane Posiedzenie")):
            continue
        out.append({"number": p.get("number") or 0, "dates": sorted(p["dates"])})
    return sorted(out, key=lambda p: p["dates"][0])


def day_range(days):
    """"17–18 grudnia 2026", "30 czerwca – 2 lipca 2027", "4 grudnia 2026"."""
    a, b = date.fromisoformat(days[0]), date.fromisoformat(days[-1])
    if a == b:
        return f"{a.day} {MONTHS[a.month - 1]} {a.year}"
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.day}–{b.day} {MONTHS[b.month - 1]} {b.year}"
    if a.year == b.year:
        return f"{a.day} {MONTHS[a.month - 1]} – {b.day} {MONTHS[b.month - 1]} {b.year}"
    return f"{a.day} {MONTHS[a.month - 1]} {a.year} – {b.day} {MONTHS[b.month - 1]} {b.year}"


def events(sittings, voted=None):
    """The calendar's events: one all-day event per sitting day ("dzień 2 z 3"). A sitting links its own page once
    it has votes (voted: the numbers that have; None: every numbered one), else the upcoming sitting's page."""
    out = []
    for s in sittings:
        name = f"{s['number']}. posiedzenie Sejmu" if s["number"] else "Posiedzenie Sejmu (planowane)"
        url = (f"posiedzenie/{s['number']}.html" if s["number"] and (voted is None or s["number"] in voted)
               else "nadchodzace-posiedzenie.html" if s["number"] else "posiedzenia.html")
        note = ("Termin z kalendarza Sejmu; numer i porządek obrad Sejm poda przed posiedzeniem."
                if not s["number"] else f"{name}, {day_range(s['dates'])}.")
        n = len(s["dates"])
        for i, day in enumerate(s["dates"], 1):
            out.append({"uid": f"posiedzenie-{day}@sejmomat", "start": day,
                        "summary": name + (f", dzień {i} z {n}" if n > 1 else ""),
                        "description": note, "url": url, "location": LOCATION})
    return out


def _plural(n, one, few, many):
    if n == 1:
        return one
    return few if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else many


def print_link(num, site_url, printed):
    """A print's page here once the build has it, else the Sejm's."""
    if printed is None or num in printed:
        return f"{site_url or ''}druk/{num}.html"
    return f"https://www.sejm.gov.pl/Sejm{TERM}.nsf/druk.xsp?nr={num}"


def item_title(text):
    """An agenda item by the law it is about ("o systemie oświaty", "Karta Nauczyciela"), as the timetable names it."""
    from .social import short_title
    t = agenda.subject(short_title(text)) or text
    return t if t.startswith("o ") else t[:1].upper() + t[1:]


def agenda_lines(upcoming, site_url="", printed=None):
    """The agenda's items in its order, a line each: "Pkt 5. o systemie oświaty (druk nr 3278: <address>)"; before
    a sitting the Sejm may publish several lists, each numbered from 1, so each list's heading goes first."""
    lines = []
    groups = upcoming.get("groups") or []
    for g in groups:
        if len(groups) > 1 and re.search(r"\w", g.get("heading") or ""):   # not a bare "***"
            lines.append(f"{g['heading'].rstrip(':')}:")
        for it in g.get("items") or []:
            prints = it.get("prints") or []
            refs = ", ".join(f"{p}: {print_link(p, site_url, printed)}" for p in prints)
            ref = f" ({'druki' if len(prints) > 1 else 'druk'} nr {refs})" if prints else ""
            lines.append(f"Pkt {it['n']}. {item_title(it.get('text') or '')}{ref}" if it.get("n")
                         else f"{item_title(it.get('text') or '')}{ref}")
    return lines


def items(voted, upcoming, site_url="", printed=None):
    """The feed's items: the next sitting (when its agenda is out) with its agenda, then the latest sittings with
    votes. voted: {sitting number: [votes]} as the build has them; printed: the prints with a page here."""
    out = []
    if upcoming:
        lines = agenda_lines(upcoming, site_url, printed)
        count = sum(len(g.get("items") or []) for g in upcoming.get("groups") or [])
        what = "trwa" if upcoming.get("under_way") else "nadchodzące"
        # the guid follows the agenda, so a reader shows it again when the agenda changes
        digest = hashlib.sha1(json.dumps(lines, ensure_ascii=False).encode()).hexdigest()[:12]
        out.append({"title": f"{upcoming['number']}. posiedzenie Sejmu ({what}), {day_range(upcoming['dates'])}",
                    "link": "nadchodzace-posiedzenie.html", "guid": f"nadchodzace-posiedzenie-{upcoming['number']}-{digest}",
                    "date": datetime.fromisoformat(f"{upcoming['dates'][0]}T09:00:00") - timedelta(days=7),
                    "description": f"Porządek obrad: {count} {_plural(count, 'punkt', 'punkty', 'punktów')}.\n"
                                   + "\n".join(lines)})
    for number in sorted(voted, reverse=True)[:RSS_ITEMS]:
        votes = voted[number]
        days = sorted({v["date"][:10] for v in votes})
        passed = [v for v in votes if v.get("motion") and v["motion"][0] == "final" and v.get("passed")]
        text = (f"{len(votes)} {_plural(len(votes), 'głosowanie', 'głosowania', 'głosowań')}; "
                f"uchwalone ustawy i uchwały: {len(passed)}.")
        if passed:
            text += " " + " ".join(f"• {(v.get('agenda') or v.get('topic') or '').strip()}" for v in passed[:12])
        out.append({"title": f"{number}. posiedzenie Sejmu, {day_range(days)}", "link": f"posiedzenie/{number}.html",
                    "date": max(v["date"] for v in votes)[:19], "description": text})
    return out


def write(site, ctx, site_url):
    """Both files into the built site."""
    base = site_url or "https://sejmomat.pl/"
    feeds.ics(site / ICS_PATH, "Posiedzenia Sejmu", events(calendar_sittings(), set(ctx["sittings"])), base,
              stamp=ctx["generated"])
    feeds.rss(site / RSS_PATH, "Sejmomat: posiedzenia Sejmu", "posiedzenia.html",
              "Posiedzenia Sejmu: nadchodzące z porządkiem obrad i zakończone z wynikami głosowań.",
              items(ctx["sittings"], ctx["upcoming"], base, ctx.get("printed")), base, RSS_PATH)
