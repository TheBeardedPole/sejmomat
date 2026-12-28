"""The sitting's plan page (harmonogram-obrad.html; series sejmomat-harmonogram-ux, 24 December 2026).

One list for the sitting under way or the next: the Chancellery's timetable (sejmomat/agenda.py timetable_days) day by
day, each slot joined to its agenda item (by print numbers: the numbers of the timetable's "pkt N" are those of the
final agenda, which the API's planned list has only after the sitting, so an item number never picks the hours), and
before the timetable is out the agenda's own lists without hours. A slot is a point (or the rest of one), a block of
votes, or a break. The row's fields are the page's: its kind, who filed the bill, its short name, the full title, its
prints, the first sentence of the AI summary where there is one. The browser adds what changes by the hour
(static/plan.js: votes, delay, "now by the plan").
"""
import hashlib
import json
import re

from . import agenda, feeds
from .i18n import N_
from .social import short_title

# kind of an agenda item: (group of the filter, label)
KINDS = {
    "Pierwsze czytanie": ("czytanie", N_("I czytanie")),
    "Sprawozdanie": ("sprawozdanie", N_("Sprawozdanie")),
    "Rozpatrzenie": ("inne", N_("Rozpatrzenie")),
    "Informacja": ("inne", N_("Informacja")),
    "Wybór": ("inne", N_("Wybór")),
    "Wyznaczenie": ("inne", N_("Wyznaczenie")),
    "Rozstrzygnięcie": ("inne", N_("Rozstrzygnięcie")),
}
VOTE_KIND = ("glosowania", N_("Głosowania"))
BREAK = re.compile(r"Przerwa|Ew\. oświadczenia")
# slots no agenda item stands behind: by what the timetable calls them
BY_LABEL = [(re.compile(r"Pytania w sprawach bieżących"), ("inne", N_("Pytania"))),
            (re.compile(r"Informacja bieżąca"), ("inne", N_("Informacja")))]


def who_of(rest):
    """Who filed the bill, from the item's title: only the kind of filer, never a club."""
    r = rest.lower()
    if re.search(r"rządow\w+ projek", r):
        return N_("rządowy")
    if re.search(r"poselsk\w+ projek", r):
        return N_("poselski")
    if "uchwale senatu" in r or re.search(r"senack\w+ projek", r):
        return N_("Senat")
    if re.search(r"obywatelsk\w+ projek", r):
        return N_("obywatelski")
    if re.search(r"komisyjn\w+ projek", r):
        return N_("komisyjny")
    if re.search(r"prezydenck\w+ projek", r):
        return N_("prezydencki")
    return ""


def item_short(rest):
    """A short name for an item: the law it changes or makes ("o ochronie małoletnich …"), a Senate resolution as
    "Uchwała Senatu: …", anything else as its title is, with a capital."""
    senate = re.search(r"uchwale Senatu w sprawie (ustawy .*)", rest)
    if senate:
        return "Uchwała Senatu: " + agenda.subject(short_title("projekt " + senate[1]))
    t = re.sub(r"^.*? o (?:rządowym|poselskim|senackim|obywatelskim|komisyjnym|prezydenckim) (?=projekcie)", "", rest)
    t = agenda.subject(short_title(t)).strip()
    return t[:1].upper() + t[1:]


def first_sentence(text):
    s = re.split(r"(?<=[.!?])\s", (text or "").strip(), maxsplit=1)[0]
    return s if len(s) <= 260 else s[:257].rstrip() + "…"


def _point_label(points):
    if not points:
        return ""
    return f"{points[0]}" if len(points) == 1 else f"{points[0]}–{points[-1]}"


def _fields(item, ai_bills):
    """The fields a row takes from the agenda item behind it."""
    if not item:
        return {"kind": "", "group": "inne", "who": "", "full": "", "root": "", "bill": "", "ai": "", "short": ""}
    group, label = KINDS.get(item["kind"], ("inne", item["kind"]))
    ai = ai_bills.get(item.get("root") or "") or {}
    return {"kind": label, "group": group, "who": who_of(item["rest"]), "full": f"{item['kind']} {item['rest']}", "root": item.get("root") or "",
            "bill": item.get("bill") or "", "ai": "" if ai.get("insufficient") else first_sentence(ai.get("summary")),
            "short": item_short(item["rest"])}


def build(upcoming, timetable_days, ai_bills):
    """The page's data, or None when no sitting is ahead: {"number", "dates", "note", "has_plan", "days" (when the
    timetable is out: [{"day", "from", "to", "n", "slots"}]), "groups" (the agenda's lists, rows without hours),
    "total" (points), "first", "last" (ISO start of the first slot, end of the last), "signature"}."""
    if not upcoming:
        return None
    ai_bills = ai_bills or {}
    items = [i for g in upcoming["groups"] for i in g["items"]]
    by_print = {}
    for it in items:
        for p in it["prints"]:
            by_print.setdefault(p, it)
    by_point = {}     # a point's first slot's fields, for its "cd." slots (no prints in them)
    days = []
    seen = set()
    for day, slots in timetable_days or []:
        rows = []
        for s in slots:
            item = next((by_print[p] for p in s["prints"] if p in by_print), None)
            brk = bool(BREAK.match(s["label"]))
            if s["vote"]:
                f = {"kind": VOTE_KIND[1], "group": VOTE_KIND[0], "who": "", "full": "", "root": "", "bill": "", "ai": "", "short": ""}
            elif brk:
                f = {"kind": "", "group": "przerwa", "who": "", "full": "", "root": "", "bill": "", "ai": "", "short": s["label"]}
            else:
                f = _fields(item, ai_bills)
                key = s["points"][0] if len(s["points"]) == 1 else None
                if not item and key in by_point:
                    f = by_point[key]
                elif not item:
                    label = re.sub(r"^Punkty? [^·]*· ?", "", s["label"])
                    for rx, (g, k) in BY_LABEL:
                        if rx.search(label):
                            f = {**f, "group": g, "kind": k}
                    f["short"] = label[:1].upper() + label[1:]
                if key is not None and item:
                    by_point.setdefault(key, f)
                if not f["short"]:
                    f = {**f, "short": re.sub(r"^Punkty? [^·]*· ?", "", s["label"])}
            rows.append({**f, "start": s["start"], "end": s["end"], "from": s["from"], "to": s["to"], "vote": s["vote"], "brk": brk,
                         "points": s["points"], "prints": s["prints"] if not s["vote"] else [], "cd": s["label"].endswith("(cd.)"),
                         "ics_start": feeds._utc(s["start"]), "ics_end": feeds._utc(s["end"]), "id": ""})
            r = rows[-1]
            if len(r["points"]) == 1 and not r["vote"] and not r["brk"] and not r["cd"] and r["points"][0] not in seen:
                seen.add(r["points"][0])
                r["id"] = f"punkt-{r['points'][0]}"
        days.append({"day": day, "from": rows[0]["from"], "to": rows[-1]["to"], "slots": rows,
                     "n": len({p for r in rows for p in r["points"]})})
    groups = []
    for gi, g in enumerate(upcoming["groups"]):
        rows = []
        for it in g["items"]:
            rows.append({**_fields(it, ai_bills), "n": it["n"], "prints": it["prints"], "id": f"punkt-{it['n']}" if gi == 0 else ""})
        groups.append({"heading": g.get("heading"), "items": rows})
    total = len({p for d in days for s in d["slots"] for p in s["points"]}) if days else len(upcoming["groups"][0]["items"]) if upcoming["groups"] else 0
    sig = hashlib.sha1(json.dumps([[(s["start"], s["end"], s["points"], s["prints"]) for s in d["slots"]] for d in days] or
                                  [[(i["n"], i["prints"]) for i in g["items"]] for g in upcoming["groups"]]).encode()).hexdigest()[:8]
    return {"number": upcoming["number"], "dates": upcoming["dates"], "note": upcoming.get("note") or "", "has_plan": bool(days), "days": days,
            "groups": groups, "total": total, "first": days[0]["slots"][0]["start"] if days else "", "last": days[-1]["slots"][-1]["end"] if days else "",
            "signature": sig}


def ics_events(plan, site_url):
    """The sitting as calendar events: one a slot with its hours (a break is left out), else one all-day event for each
    day; the plan's address in each."""
    n = plan["number"]
    url = "harmonogram-obrad.html"
    out = []
    if plan["has_plan"]:
        for d in plan["days"]:
            for s in d["slots"]:
                if s["brk"]:
                    continue
                if s["vote"]:
                    what = "Głosowania" + (f" (punkty {_point_label(s['points'])})" if s["points"] else "")
                else:
                    what = (f"Punkt {_point_label(s['points'])}: " if s["points"] else "") + s["short"]
                out.append({"uid": f"plan-{n}-{s['start']}@sejmomat.pl", "start": s["start"], "end": s["end"],
                            "summary": f"{n}. posiedzenie Sejmu: {what}", "description": s["full"] or "",
                            "url": f"{url}#{s['id']}" if s["id"] else url,
                            "location": "Sejm RP, Warszawa"})
    else:
        for day in plan["dates"]:
            out.append({"uid": f"plan-{n}-{day}@sejmomat.pl", "start": day, "end": "", "summary": f"{n}. posiedzenie Sejmu",
                        "description": "Godziny punktów pojawią się w kalendarzu, gdy Kancelaria Sejmu opublikuje plan.",
                        "url": url, "location": "Sejm RP, Warszawa"})
    return out


def rss_items(plan, generated):
    """One item for the plan as it stands: a changed plan has a new guid, so a reader shows it again."""
    n = plan["number"]
    when = generated
    if plan["has_plan"]:
        slots = sum(len(d["slots"]) for d in plan["days"])
        title = f"{n}. posiedzenie Sejmu: plan godzin ({slots} pozycji w {len(plan['days'])} dniach)"
        desc = "Planowany czas punktów porządku obrad. To plan: obrady często się przesuwają."
    else:
        title = f"{n}. posiedzenie Sejmu: porządek obrad ({plan['total']} punktów), plan godzin jeszcze niepublikowany"
        desc = plan["note"] or "Plan godzin pojawi się, gdy Kancelaria Sejmu go opublikuje."
    return [{"title": title, "link": "harmonogram-obrad.html", "guid": f"sejmomat-plan-{n}-{plan['signature']}", "date": when, "description": desc}]


def write(site, plan, site_url, generated):
    """kalendarz/harmonogram.ics (the sitting with its hours) and kanal/harmonogram.xml (the plan as it stands)."""
    if not plan:
        return
    feeds.ics(site / "kalendarz" / "harmonogram.ics", f"Sejmomat: {plan['number']}. posiedzenie Sejmu", ics_events(plan, site_url), site_url, stamp=generated)
    feeds.rss(site / "kanal" / "harmonogram.xml", "Sejmomat: plan posiedzenia Sejmu", "harmonogram-obrad.html",
              "Porządek obrad i plan godzin najbliższego posiedzenia Sejmu; nowy wpis, gdy się zmienią.", rss_items(plan, generated), site_url,
              "kanal/harmonogram.xml")
