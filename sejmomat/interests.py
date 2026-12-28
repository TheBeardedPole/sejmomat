"""Interests on the home page: what happened lately in the topics a reader
follows, and MPs whose documented work is on those topics.

data/interests.json lists a handful of broad interests (health, education,
...), each a set of tags from data/tags.json, committees and the ministers
interpellations are addressed to. Everything here is matched through that one
file, so finer tagging later changes the data, not the page:

- a bill matches an interest when it has one of its tags or was sent to one
  of its committees (the processes' stages); its votes, stages and agenda
  items match with it. Amendment votes are not matched one by one (their
  descriptions do not say what an amendment is about): a bill's amendment
  votes at a sitting are counted together and shown as such, the topic taken
  from the bill and marked as taken from it.
- an MP matches through a role in one of its committees, interpellations and
  written questions to its ministers, and bills with its tags that the MP
  signed or presents.

The page (static/home.js) reads the result, dane/zainteresowania.json, only
for a reader who has picked interests; the choice stays in their browser.
Every match carries its reason, shown next to it.
"""
import json
from collections import defaultdict
from datetime import date, timedelta

from . import places, professions, schools
from .config import DATA, TERM
from .clubs import short as club_short
from .i18n import N_, polish_key

PATH = DATA / "interests.json"
DAYS = 30            # events shown: the last 30 days
MP_DAYS = 90         # an MP's recent work counts more
MP_MIN_SCORE = 3     # below this an MP is not suggested: too little to go on
MP_PER_INTEREST = 12
# stages worth showing on their own (the rest are steps on the way)
STAGES = {
    N_("Projekt wpłynął do Sejmu"), N_("I czytanie na posiedzeniu Sejmu"), N_("I czytanie w komisjach"),
    N_("II czytanie na posiedzeniu Sejmu"), N_("III czytanie na posiedzeniu Sejmu"), N_("Uchwalono"), N_("Odrzucono"),
    N_("Stanowisko Senatu"), N_("Prezydent podpisał ustawę"), N_("Wniosek Prezydenta (weto)"), N_("Wycofano"),
    N_("Prezydent skierował ustawę do Trybunału Konstytucyjnego"), N_("nie uchwalona ponownie po wecie Prezydenta"),
}
WHOLE = ("final", "reject_bill", "reject_senate", "veto")   # votes on a bill as a whole
# committee roles, as the API names them, and their weight
ROLES = {"przewodniczący": 4, "przewodnicząca": 4, "zastępca przewodniczącego": 3, "zastępczyni przewodniczącego": 3}
MEMBER = 2


def load():
    data = json.loads(PATH.read_text(encoding="utf-8")) if PATH.exists() else {}
    return data.get("interests") or []


def bill_matches(tags, committees, spec):
    """{interest id: [reason]} for a bill with these tags and committees; a
    reason is ("tag", tag) or ("committee", code)."""
    out = {}
    for i in spec:
        why = [("tag", t) for t in tags if t in i["tags"]] + [("committee", c) for c in committees if c in i["committees"]]
        if why:
            out[i["id"]] = why
    return out


def _stage_committees(proc):
    return sorted({s["committee"] for s in (proc or {}).get("stages", []) if s.get("committee") and s["committee"] != "Sejm"})


def events(spec, bills, by_id, procs, upcoming, today):
    """The last DAYS days' events that match an interest, newest first:
    whole-bill votes, a bill's amendment votes at a sitting (counted together),
    a bill's stages, and items on the next sitting's agenda. Each names the
    sitting ("p") when it happened on a sitting's day.

    bills: {root: {"title", "tags"}}; by_id: votes with "date", "sitting",
    "votingNumber", "bill", "motion", "outcome", "outcome_class"; procs: the
    processes (sejmomat/processes.py); upcoming: the next sitting's agenda
    (sejmomat/agenda.py) with each item's "bill" (a root with a page here) and
    "root" (the process its prints belong to)."""
    since = (today - timedelta(days=DAYS)).isoformat()
    match = {}

    def matches(root):
        if root not in match:
            b = bills.get(root) or {}
            match[root] = bill_matches(b.get("tags", []), _stage_committees(procs.get(root)), spec)
        return match[root]

    def title(root):
        return (bills.get(root) or {}).get("title") or (procs.get(root) or {}).get("title") or ""

    recent = [v for v in by_id.values() if (v.get("date") or "")[:10] >= since]
    day_sitting = {v["date"][:10]: v["sitting"] for v in recent}
    if upcoming and upcoming.get("number"):
        day_sitting.update({d: upcoming["number"] for d in upcoming["dates"]})
    # a bill's amendment votes per sitting: [count, adopted, last day, first vote]
    amended = {}
    for v in sorted(recent, key=lambda v: (v["date"], v["votingNumber"])):
        if v.get("amendments") and v.get("bill"):
            a = amended.setdefault((v["bill"], v["sitting"]), [0, 0, "", v])
            a[0] += 1
            a[1] += v.get("outcome_class") == "adopted"
            a[2] = v["date"][:10]

    out = []
    for v in recent:
        root = v.get("bill")
        if not root or not v.get("motion") or v["motion"][0] not in WHOLE:
            continue
        if m := matches(root):
            n, adopted, _, _ = amended.get((root, v["sitting"]), (0, 0, "", None))
            out.append({"k": "vote", "d": v["date"][:10], "t": title(root), "root": root,
                        "url": f"glosowanie/{v['sitting']}-{v['votingNumber']}.html", "bill": root in bills,
                        "s": v.get("outcome") or "", "o": v.get("outcome_class") or "", "m": m,
                        "p": v["sitting"], "n": v["votingNumber"], "mo": v["motion"][0],
                        "c": [v.get("yes", 0), v.get("no", 0), v.get("abstain", 0)], "a": [n, adopted],
                        # the rest of the bar: those who did not vote, and the votes "za" the vote needed
                        "x": v.get("notParticipating", 0), "mv": v.get("majorityVotes", 0)})
    for (root, sitting), (n, adopted, day, first) in amended.items():
        if m := matches(root):
            url = f"ustawa/{root}.html#poprawki" if root in bills else f"glosowanie/{sitting}-{first['votingNumber']}.html"
            out.append({"k": "amend", "d": day, "t": title(root), "root": root, "url": url, "bill": root in bills,
                        "s": "", "o": "", "m": m, "p": sitting, "a": [n, adopted]})
    for root, p in procs.items():
        stages = [s for s in p.get("stages", [])
                  if s.get("depth") == 0 and s.get("name") in STAGES and (s.get("date") or "") >= since]
        if stages and (m := matches(root)):
            # a bill with no page here (no vote yet) links to its process on the Sejm's site
            url = f"ustawa/{root}.html" if root in bills else f"https://www.sejm.gov.pl/Sejm{TERM}.nsf/PrzebiegProc.xsp?nr={root}"
            for s in stages:
                out.append({"k": "stage", "d": s["date"], "t": p.get("title") or title(root), "root": root,
                            "url": url, "bill": root in bills, "s": s["name"], "o": "", "m": m,
                            **({"p": day_sitting[s["date"]]} if s["date"] in day_sitting else {})})
    if upcoming:
        day = upcoming["dates"][0]
        for g in upcoming.get("groups", []):
            for item in g["items"]:
                root = item.get("bill") or item.get("root")
                if root and (m := matches(root)):
                    out.append({"k": "agenda", "d": day, "t": f"{item.get('kind', '')} {item.get('rest', '')}".strip(),
                                "root": root, "url": f"nadchodzace-posiedzenie.html#punkt-{item['n']}", "bill": root in bills,
                                "s": "", "o": "", "m": m, "n": item["n"],
                                **({"p": upcoming["number"]} if upcoming.get("number") else {})})
    # one stage per bill and day (several on a day: the last is the furthest along)
    seen, kept = set(), []
    for e in sorted(out, key=lambda e: (e["d"], e["k"] != "stage"), reverse=True):
        key = (e["k"], e["root"], e["d"]) if e["k"] == "stage" else id(e)
        if key not in seen:
            seen.add(key)
            kept.append(e)
    return kept


def question_points(recent, older):
    """3 for five or more questions in the last MP_DAYS days, 2 for any, 1 for
    five or more older ones, else 0."""
    return 3 if recent >= 5 else 2 if recent else 1 if older >= 5 else 0


def suggested_mps(spec, mp_rows, committees, bills, today):
    """{interest id: [{"id", "score", "why": [reason]}]}, best first, for MPs in
    office: the best MP_PER_INTEREST and the best of each club not among them; a reason is {"k": "committee", "code", "fn"}, {"k": "questions",
    "n", "recent", "to"} or {"k": "bills", "n", "root"} (the latest bill)."""
    club = {r["mp"]["id"]: r["mp"].get("club") or "" for r in mp_rows}
    out = {}
    for iid, rows in scored_mps(spec, mp_rows, committees, bills, today).items():
        # the best of every club too, so that the page can suggest one MP from each
        kept, clubs = rows[:MP_PER_INTEREST], {club[x["id"]] for x in rows[:MP_PER_INTEREST]}
        for x in rows[MP_PER_INTEREST:]:
            if club[x["id"]] not in clubs:
                clubs.add(club[x["id"]])
                kept.append(x)
        out[iid] = kept
    return out


def scored_mps(spec, mp_rows, committees, bills, today):
    """{interest id: [{"id", "score", "why"}]}: every MP in office who works on the interest
    (score of MP_MIN_SCORE or more), best first; suggested_mps keeps the best of them, the
    seating plan on the home page (dane/sala.json) marks them all."""
    recent = (today - timedelta(days=MP_DAYS)).isoformat()
    roles = defaultdict(dict)   # mp -> {committee code: function}
    for c in committees:
        for m in c.get("members", []):
            roles[m["id"]][c["code"]] = m.get("function") or ""
    signed = defaultdict(list)   # mp -> [(date, root, tags)]
    for root, b in bills.items():
        for mp in b.get("mps", []):
            signed[mp].append((b.get("date") or "", root, b.get("tags", [])))

    out = {}
    for i in spec:
        ministers, rows = set(i["ministers"]), []
        for r in mp_rows:
            mp = r["mp"]
            if not mp.get("active", True):
                continue
            score, why = 0.0, []
            for code, fn in sorted(roles.get(mp["id"], {}).items()):
                if code in i["committees"]:
                    score += ROLES.get(fn, MEMBER)
                    why.append({"k": "committee", "code": code, "fn": fn})
            qs = [q for q in r.get("questions", []) if ministers & set(q.get("to", []))]
            if qs:
                n_recent = sum(1 for q in qs if (q.get("date") or "") >= recent)
                # in tiers, like a committee role, not one point a question: counted one by one,
                # questions (an opposition tool far more than a governing side's) outweighed everything
                score += question_points(n_recent, len(qs) - n_recent)
                to = sorted({t for q in qs for t in q["to"] if t in ministers})
                why.append({"k": "questions", "n": len(qs), "recent": n_recent, "to": to})
            mine = sorted((x for x in signed.get(mp["id"], []) if set(x[2]) & set(i["tags"])), reverse=True)
            if mine:
                score += min(3, len(mine))
                why.append({"k": "bills", "n": len(mine), "root": mine[0][1]})
            if score >= MP_MIN_SCORE:
                rows.append({"id": mp["id"], "score": round(score, 2), "why": why})
        rows.sort(key=lambda x: (-x["score"], x["id"]))
        out[i["id"]] = rows
    return out


def build(ctx, procs, committees, spec=None, today=None, en=None):
    """dane/zainteresowania.json: the interests, the events and the MPs; `en`
    translates a status (vote outcome, stage) for the English pages."""
    spec = load() if spec is None else spec
    today = today or date.today()
    bills = {b["root"]: {"title": b["title"], "tags": b.get("tags", []), "date": b.get("last") or "",
                         "mps": ((b.get("author") or {}).get("mps") or [])} for b in ctx["bills"]}
    names = ctx.get("committee_names", {})
    mps = {r["mp"]["id"]: r["mp"] for r in ctx["mp_rows"]}
    suggested = suggested_mps(spec, ctx["mp_rows"], committees, bills, today)
    found = events(spec, bills, ctx["by_id"], procs, ctx.get("upcoming"), today)
    for e in found:
        e["se"] = en(e["s"]) if en and e["s"] else e["s"]
    # the days of the sittings events name, for the page's headings
    days = defaultdict(set)
    for v in ctx["by_id"].values():
        days[v["sitting"]].add(v["date"][:10])
    if (u := ctx.get("upcoming")) and u.get("number"):
        days[u["number"]].update(u["dates"])
    return {
        "generated": today.isoformat(), "days": DAYS,
        "interests": [{"id": i["id"], "pl": i["pl"], "en": i["en"]} for i in spec],
        "committees": {c: names.get(c, c) for i in spec for c in i["committees"]},
        "events": found,
        "sittings": {p: [min(days[p]), max(days[p])] for p in sorted({e["p"] for e in found if "p" in e})},
        "upcoming": u["number"] if (u := ctx.get("upcoming")) and not u.get("under_way") else None,
        # club: the id (suggestions are one per club); clubName: as readers know it ("Rozwój Plus")
        "mps": {mid: {"name": mps[mid]["firstLastName"], "club": mps[mid].get("club") or "",
                      "clubName": club_short(mps[mid].get("club") or ""),
                      "district": mps[mid].get("districtName") or "", "districtNum": mps[mid].get("districtNum")}
                for rows in suggested.values() for mid in (x["id"] for x in rows)},
        "bills": {x["root"]: bills[x["root"]]["title"] for rows in suggested.values() for y in rows
                  for x in y["why"] if x["k"] == "bills" and x["root"] in bills},
        "suggested": suggested,
    }


def hall(ctx, committees, spec=None, today=None):
    """dane/sala.json for the seating plan on the home page (static/home.js): every seat
    with its MP (data/seating.json, read from the Chancellery's plan by tools/seating.py),
    every MP's name, club and figures (the plan's other views), and per interest the MPs who
    work on it, with their score (scored_mps). None without a seating plan."""
    path = DATA / "seating.json"
    if not path.exists():
        return None
    plan = json.loads(path.read_text(encoding="utf-8"))
    spec = load() if spec is None else spec
    today = today or date.today()
    bills = {b["root"]: {"title": b["title"], "tags": b.get("tags", []), "date": b.get("last") or "",
                         "mps": ((b.get("author") or {}).get("mps") or [])} for b in ctx["bills"]}
    mps = {r["mp"]["id"]: r["mp"] for r in ctx["mp_rows"] if r["mp"].get("active", True)}
    school = schools.load()
    fields = [n for n, _ in schools.FIELDS] + [schools.OTHER]

    def study(text):
        """[degree, field of study] as indexes, -1 each when the MP's school is not known."""
        if text is None:
            return [-1, -1]
        d, f = schools.degree(text), schools.field(text)
        return [(schools.DEGREES + [schools.NONE]).index(d), fields.index(f) if f else -1]
    seats = [[s["x"], s["y"], s["mp"] if s["mp"] in mps else None] for _, s in sorted(plan["seats"].items(), key=lambda kv: int(kv[0]))]
    scored = scored_mps(spec, ctx["mp_rows"], committees, bills, today)
    return {
        "aspect": plan["aspect"], "source": plan.get("source"),
        "seats": seats,
        # [name, club id, club as readers know it, constituency, turnout, speeches, questions,
        #  breaks of the club line, terms served (since 1997), constituency number, profession as
        #  stated, its field (an index into "fields", sejmomat/professions.py), education level (an
        #  index into "education", len(education) when not given), age in years (0 when not given),
        #  degree and field of study (indexes into "degrees" and "study_fields", -1 when not known),
        #  share of their votes against the club line]
        "mps": {r["mp"]["id"]: [r["mp"]["firstLastName"], r["mp"].get("club") or "niez.", club_short(r["mp"].get("club") or ""),
                                r["mp"].get("districtName") or "", round(r["turnout"], 4),
                                (r.get("speeches") or {}).get("spoken", 0) + (r.get("speeches") or {}).get("written", 0),
                                len(r.get("questions") or []), r["rebel_count"], len(r.get("terms") or [1]),
                                r["mp"].get("districtNum"), (r["mp"].get("profession") or "").strip(),
                                professions.ORDER.index(professions.field(r["mp"].get("profession"))),
                                professions.education(r["mp"].get("educationLevel")),
                                professions.age(r["mp"].get("birthDate"), today) or 0,
                                *study(school.get(str(r["mp"]["id"]))), round(r["rebel_rate"], 4)]
                for r in ctx["mp_rows"] if r["mp"]["id"] in mps},
        # the towns and the voivodeship of each constituency, for the search (sejmomat/places.py)
        "places": places.by_district(),
        "population": places.population(),   # the bigger of the towns found first (Opole before Opole Lubelskie)
        "fields": professions.ORDER,
        "education": professions.EDUCATION,
        # degree and field of study only once most MPs' schools are known (a few would mislead)
        **({"degrees": schools.DEGREES + [schools.NONE], "study_fields": fields}
           if sum(1 for m in mps if str(m) in school) >= 0.9 * len(mps) else {}),
        "voivodeships": {r["mp"]["districtNum"]: r["mp"]["voivodeship"] for r in ctx["mp_rows"]
                         if r["mp"].get("districtNum") and r["mp"].get("voivodeship")},
        "active": {iid: {x["id"]: x["score"] for x in rows} for iid, rows in scored.items()},
    }


# ---- the topics' own pages (tematy.html in sections, dzial/<id>.html), their feeds and calendars
# (series ux/wybory/sejmomat-tematy-ux.json). The interests above are the "działy": a reader follows
# one, and each gathers the bills' topics (data/tags.json) it lists.

# the steps that settle a bill, beside the votes on it as a whole: what "Tylko rozstrzygnięcia" keeps
# (the same as static/home.js IMPORTANT_STAGES, which the home page weighs its highlights by)
DECISIVE_STAGES = {
    "Uchwalono", "Odrzucono", "Prezydent podpisał ustawę", "Wniosek Prezydenta (weto)",
    "Prezydent skierował ustawę do Trybunału Konstytucyjnego", "nie uchwalona ponownie po wecie Prezydenta",
}
EXAMPLES = 3          # bills' topics shown under a dział in the survey
RECENT_BILLS = 6      # bills on a dział's page


def decisive(e):
    """A vote on a bill as a whole, or a stage that settles it (static/topics.js decisive)."""
    return e["k"] == "vote" or (e["k"] == "stage" and e["s"] in DECISIVE_STAGES)


def listing(spec, tag_rows):
    """The interests for the pages and the survey: id, names, the bills' topics with a page in each
    ([{"tag", "slug", "n"}], by name), those without a page yet, and as examples the EXAMPLES with the
    most bills and votes."""
    by_tag = {t["tag"]: t for t in tag_rows}
    out = []
    for i in spec:
        rows = sorted((by_tag[t] for t in i["tags"] if t in by_tag), key=lambda t: (-len(t["bills"]) - len(t["votes"]), t["tag"]))
        tags = [{"tag": t["tag"], "slug": t["slug"], "n": len(t["bills"]) + len(t["votes"])} for t in rows]
        out.append({"id": i["id"], "pl": i["pl"], "en": i["en"], "tags": sorted(tags, key=lambda t: polish_key(t["tag"])),
                    "unpaged": sorted((t for t in i["tags"] if t not in by_tag), key=polish_key),
                    "ex": [t["tag"] for t in tags[:EXAMPLES]]})
    return out


def without_interest(spec, tag_rows):
    """The bills' topics with a page that no interest lists ([{"tag", "slug", "n"}], by name)."""
    listed = {t for i in spec for t in i["tags"]}
    return sorted(({"tag": t["tag"], "slug": t["slug"], "n": len(t["bills"]) + len(t["votes"])}
                   for t in tag_rows if t["tag"] not in listed), key=lambda t: polish_key(t["tag"]))


def by_bill(events):
    """Each bill once, as a line of its steps: [{"root", "t", "url", "bill", "stops": [events, oldest
    first], "vote": its latest vote as a whole or None, "last": the newest step's day}], newest first."""
    bills = {}
    for e in events:
        b = bills.setdefault(e["root"], {"root": e["root"], "t": e["t"], "url": e["url"], "bill": e["bill"], "stops": []})
        b["stops"].append(e)
        if e["k"] in ("vote", "stage"):
            b["t"] = e["t"]   # the bill's title, not an agenda item's wording
        if e["k"] == "stage":
            b["url"] = e["url"]   # its process on the Sejm's site when it has no page here
    out = []
    for b in bills.values():
        b["stops"].sort(key=lambda e: (e["d"], e["k"] == "vote"))
        votes = [e for e in b["stops"] if e["k"] == "vote"]
        b["vote"] = votes[-1] if votes else None
        b["last"] = b["stops"][-1]["d"]
        if b["bill"]:
            b["url"] = f"ustawa/{b['root']}.html"
        out.append(b)
    out.sort(key=lambda b: (b["last"], b["root"]), reverse=True)
    return out


def overview(spec, data, club_order):
    """{interest id: what its page shows}: the last DAYS days' figures ("events", "bills", "votes",
    "decisive"), the bills that moved (by_bill, the newest RECENT_BILLS, with "more" left), and one
    MP of each club and koło (its best in the interest, data["suggested"]), the clubs in
    `club_order` (largest first), independents last."""
    out = {}
    rank = {c: k for k, c in enumerate(club_order)}
    for i in spec:
        iid = i["id"]
        mine = [e for e in data["events"] if iid in e.get("m", {})]
        bills = by_bill(mine)
        best = {}
        for row in data["suggested"].get(iid, []):
            club = (data["mps"].get(row["id"]) or {}).get("club") or ""
            best.setdefault(club, row)
        mps = sorted(best.items(), key=lambda kv: (kv[0] == "", rank.get(kv[0], len(rank)), kv[0]))
        out[iid] = {
            "events": len(mine), "bills": len(bills),
            "votes": sum(1 for e in mine if e["k"] == "vote"), "decisive": sum(1 for e in mine if decisive(e)),
            "recent": bills[:RECENT_BILLS], "more": max(0, len(bills) - RECENT_BILLS),
            "mps": [{**row, **data["mps"].get(row["id"], {})} for _, row in mps],
        }
    return out


def tag_interests(spec):
    """{bills' topic: [interest id]} (a topic can sit in more than one)."""
    out = defaultdict(list)
    for i in spec:
        for t in i["tags"]:
            out[t].append(i["id"])
    return dict(out)


# ---- RSS and iCalendar, one file per interest (kanal/dzial-<id>.xml, kalendarz/dzial-<id>.ics)
KIND_PL = {"vote": "Głosowanie", "amend": "Poprawki i wnioski", "stage": "Etap prac", "agenda": "W porządku obrad"}
MOTION_PL = {"final": "Głosowanie nad całością", "reject_bill": "Wniosek o odrzucenie projektu",
             "reject_senate": "Wniosek Senatu o odrzucenie ustawy", "veto": "Ponowne uchwalenie po wecie"}


def _xml(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _event_line(e):
    """What an event was, in a few words: "Uchwalono", "Głosowanie nad całością: Ustawa przyjęta (230 za, …)"."""
    if e["k"] == "vote":
        y, n, a = e.get("c") or (0, 0, 0)
        return f"{MOTION_PL.get(e.get('mo'), KIND_PL['vote'])}: {e['s']} ({y} za, {n} przeciw, {a} wstrzymało się)"
    if e["k"] == "amend":
        n, k = e.get("a") or (0, 0)
        return f"{KIND_PL['amend']}: {n} głosowań, przyjęto {k}"
    if e["k"] == "agenda":
        return f"{KIND_PL['agenda']}: punkt {e.get('n', '')}" + (f", {e['p']}. posiedzenie" if e.get("p") else "")
    return e["s"] or KIND_PL[e["k"]]


def rss(interest, events, site_url, generated):
    """An RSS 2.0 feed of the interest's events (the last DAYS days, newest first): each a step of a
    bill, linked to its page on the site (site_url: the site's address, ending in "/")."""
    from email.utils import format_datetime
    from datetime import datetime, timezone

    def when(day):
        y, m, d = (int(x) for x in day[:10].split("-"))
        return format_datetime(datetime(y, m, d, 12, tzinfo=timezone.utc))
    page = f"{site_url}dzial/{interest['id']}.html"
    items = []
    for e in sorted((e for e in events if interest["id"] in e.get("m", {})), key=lambda e: (e["d"], e["k"]), reverse=True):
        url = e["url"] if e["url"].startswith("http") else f"{site_url}{e['url']}"
        guid = f"sejmomat-{interest['id']}-{e['k']}-{e['root']}-{e['d']}-{e.get('n') or e.get('s') or ''}"
        items.append(f"<item><title>{_xml(e['t'])}</title><link>{_xml(url)}</link>"
                     f"<description>{_xml(_event_line(e))}</description><pubDate>{when(e['d'])}</pubDate>"
                     f"<guid isPermaLink=\"false\">{_xml(guid)}</guid></item>")
    return ("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<rss version=\"2.0\"><channel>"
            f"<title>Sejmomat: {_xml(interest['pl'])}</title><link>{_xml(page)}</link>"
            f"<description>Głosowania, etapy prac i porządek obrad Sejmu w dziale {_xml(interest['pl'])}</description>"
            f"<language>pl</language><lastBuildDate>{format_datetime(generated.astimezone(timezone.utc))}</lastBuildDate>"
            + "".join(items) + "</channel></rss>\n")


def _ics_text(s):
    return str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _ics_fold(line):
    """Lines of at most 75 octets, continued with a space (RFC 5545 3.1)."""
    out, cur = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > (75 if not out else 74):
            out.append(cur.decode("utf-8"))
            cur = b""
        cur += b
    out.append(cur.decode("utf-8"))
    return "\r\n ".join(out)


def ics(interest, upcoming, planned, events, site_url, generated):
    """An iCalendar file of the sittings ahead (all-day, first to last day), the next one's agenda items
    in the interest in its description: a calendar that subscribes to it picks up changes itself."""
    def day(d):
        return d.replace("-", "")

    def after(d):
        return (date.fromisoformat(d) + timedelta(days=1)).isoformat().replace("-", "")
    stamp = generated.strftime("%Y%m%dT%H%M%S")
    sittings = ([upcoming] if upcoming and upcoming.get("dates") else []) + [p for p in planned or [] if p.get("dates")]
    items = {e["n"]: e for e in events if e["k"] == "agenda" and interest["id"] in e.get("m", {})}
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Sejmomat//Tematy//PL", "CALSCALE:GREGORIAN",
             f"X-WR-CALNAME:{_ics_text('Sejmomat: ' + interest['pl'])}", "X-PUBLISHED-TTL:PT12H"]
    for k, p in enumerate(sittings):
        dates = sorted(p["dates"])
        num = p.get("number") if str(p.get("number") or "0") != "0" else None
        title = f"{num}. posiedzenie Sejmu" if num else "Posiedzenie Sejmu (planowane)"
        desc = []
        if k == 0 and upcoming and p is upcoming and items:
            desc = [f"W dziale {interest['pl']}:"] + [f"punkt {n}: {e['t']}" for n, e in sorted(items.items(), key=lambda x: int(x[0]) if x[0].isdigit() else 0)]
        url = f"{site_url}nadchodzace-posiedzenie.html" if p is upcoming else f"{site_url}dzial/{interest['id']}.html"
        lines += ["BEGIN:VEVENT", f"UID:sejmomat-{interest['id']}-{dates[0]}@sejmomat", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{day(dates[0])}", f"DTEND;VALUE=DATE:{after(dates[-1])}",
                  f"SUMMARY:{_ics_text(title + (' · ' + str(len(items)) + ' pkt. w dziale ' + interest['pl'] if desc else ''))}",
                  *([f"DESCRIPTION:{_ics_text(chr(10).join(desc))}"] if desc else []),
                  f"URL:{url}", "TRANSP:TRANSPARENT", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_ics_fold(l) for l in lines) + "\r\n"
