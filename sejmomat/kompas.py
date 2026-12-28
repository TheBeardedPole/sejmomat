"""Kompas sejmowy (kompas.html, static/kompas.js): the reader answers real votes of the term,
is matched with the clubs and sitting MPs, and is seated in the chamber's plan (dane/sala.json) at the
seat of the MP who voted most like them.

data/kompas.json lists the votes in question order, each with a tier (1 = in the 30-question
version, 2 = from 60, 3 = only in the 100), a question about the law itself ("tak" = for the law)
and a short label. data/ai/kompas.json holds an AI explanation per question (written by Claude
subagents from the vote's title, the bill's summary or print and the amendment's text). Its soc/econ fields (editorial axis tags from the earlier map version) are not
used now. data/ai/kompas_stances.json holds, per question, the clubs' lines with the reasons for them (AI,
from the club votes, the bills' summaries and quotes from the debates), shown with the results. `build` writes what the page needs to dane/kompas.json:

- a position per question in the law's terms: Y for the law, N against, A abstain. For a motion to
  reject (and a vote on rejecting a Senate amendment) the ballots are flipped: "za" the motion is
  against the law.
- clubs: the sitting clubs, each club's line on every question from its current members' ballots
  (so a club formed mid-term is placed by how its MPs voted before), "-" where fewer than 60% of
  those who voted agreed or none voted;
- MPs: every sitting MP's own position per question, "-" when they did not vote.
"""
import json
import re
from collections import Counter


from . import store
from .config import DATA
from .i18n import polish_key
from .refs import prints_in_title

TIER_SIZES = {1: 30, 2: 60, 3: 100}
COHESION = 0.6
LONG = 8     # "dla bezrobotnych": every substantive vote (long_set), in its own file
BUDGET = 9   # the length number of the separate set of budget amendments (tier 9 in data/kompas.json: only there)
FLIP = {"Y": "N", "N": "Y", "A": "A"}


def load():
    """data/kompas.json: {"questions": [...], "budget": [ids of the budget set, in its order]}."""
    path = DATA / "kompas.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def stances():
    """data/ai/kompas_stances.json: {question id: [{"who": clubs, "pos": their line, "why": [reasons]}]}."""
    path = DATA / "ai" / "kompas_stances.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return {k: v for k, v in data.items() if not k.startswith("_")}


def sittings():
    """data/kompas_sittings/<N>.json (tools/kompas_sitting.py): a question set per sitting, newest first."""
    out = []
    for path in (DATA / "kompas_sittings").glob("*.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("questions"):
            out.append(doc)
    return sorted(out, key=lambda d: -d["sitting"])


def explanations():
    """data/ai/kompas.json: {question id: an AI-written explanation of the vote}, shown under each question."""
    path = DATA / "ai" / "kompas.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


# Polish first names: a woman's ends in -a, a man's almost never (these few do). The API gives no gender;
# checked on the 460 sitting MPs of 9 December 2026, all right. Used only for "Mój/Moja nemezis".
MALE_IN_A = {"Kuba", "Barnaba", "Bonawentura", "Kosma", "Jarema"}


def female(name):
    first = (name or "").split()[0] if name else ""
    return first.endswith("a") and first not in MALE_IN_A


def flipped(v):
    """True when "za" in this vote is a vote against the law (a motion to reject it, or the
    rejection of a Senate amendment)."""
    if v.get("senate"):
        # a Senate amendment: "za" rejects it; the Senate's motion to reject the law: "za" rejects
        # the Senate's resolution, so keeps the law
        return bool(v.get("amendments"))
    return "odrzuc" in (v.get("topic") or "").lower()


def line(counts):
    t = sum(counts[k] for k in "YNA")
    if not t:
        return "-"
    k = max("YNA", key=lambda x: counts[x])
    return k if counts[k] / t >= COHESION else "-"


def _question(v, qid, tier, q, short, by=None, note=None, ai=None, explain=None):
    """A question for the page and the vote's positions in the law's terms ({mp: Y/N/A})."""
    flip = flipped(v)
    pos = {}
    for club, groups in v["ballots"].items():
        for k, ids in groups.items():
            if k not in "YNA":
                continue
            kk = FLIP[k] if flip else k
            for mp in ids:
                pos[mp] = kk
    # an amendment is asked about itself: the bill's summary would describe something else
    amend = bool(v.get("amendments")) or (v.get("topic") or "").lower().startswith(("poprawk", "wniosek mniejszości", "wnioski mniejszości"))
    summary = (ai.get(v.get("bill")) or {}).get("summary") if ai and v.get("bill") and not amend else None
    return {
        "id": qid, "tier": tier, "q": q, "short": short,
        "flip": flip, "date": v["date"][:10], "outcome": v.get("outcome"),
        "yes": v["yes"], "no": v["no"], "abstain": v["abstain"],
        "ai": summary, "amend": amend, "by": by, "note": note, "explain": explain,
        "budget": "budżetow" in (v.get("title") or ""),
    }, pos


def _vid(v):
    return f"{v['sitting']}-{v['votingNumber']}"


def _law(v, bills):
    """The law a vote is about, from its bill's title (else the vote's agenda item): "o …", "– Kodeks …"."""
    title = ((bills.get(v.get("bill")) or {}).get("title") or v.get("agenda") or v.get("title") or "").strip().rstrip(".")
    m = re.search(r"projek\w*\s+ustawy\s+(.*?)(?:\s*\(druk.*)?$", title, re.I | re.S)
    return re.sub(r"\s+", " ", m[1] if m else title).strip()


def _short(law):
    from .agenda import subject
    t = subject("zmiana ustawy " + law[len("o zmianie ustawy "):]) if law.startswith("o zmianie ustawy ") else law
    t = t.lstrip("–- ")
    t = t[:1].upper() + t[1:]
    return t if len(t) <= 90 else t[:88].rsplit(" ", 1)[0] + "…"


AMEND_TEXT_MAX = 900
GOVERNMENT = re.compile(r"wyboru .*na Prezesa Rady Ministrów|wyboru członków Rady Ministrów", re.I)


def _root_num(v):
    try:
        return int(re.match(r"\d+", str(v.get("bill") or ""))[0])
    except (TypeError, ValueError):
        return 0


def _item_text(v, a):
    """An amendment's text read straight from its print when the parser found none (the minority motions to
    the 2025 budget, the Senate's budget resolutions): item "N)" up to "N+1)", without the notes and names
    after it."""
    from .model import print_text
    src = a.get("source") or (prints_in_title(v.get("title")) or [None])[0]
    text = print_text(src) if src else None
    if not text:
        return ""
    for marker in ("wnioski mniejszości:", "następujące poprawki"):
        if a["kind"] != "amendment" and marker in text:
            text = text[text.index(marker):]
            break
    n = a["number"]
    m = re.search(rf"(?ms)^\s*{n}\)\s+(.*?)(?=^\s*{n + 1}\)\s|\Z)", text)
    if not m:
        return ""
    t = re.sub(r"\s+", " ", m[1]).strip()
    t = re.split(r"\s(?:Wnios\w* nr [\d, i]+ należy|Poprawk\w* nr [\d, i]+ należy|Pos[łe]\w* [A-ZŁŚŻ]|do załącznika nr|do części tekstowej)", t)[0]
    return t.strip()


def long_set(ctx):
    """The "dla bezrobotnych" set, every substantive vote of the term in date order: the vote on the whole of
    each law (the latest when a bill had more than one; resolutions left out), every amendment, minority motion
    and Senate amendment to a budget law (a Senate one only when its text is kept), and the votes overriding a veto, unless the same law was voted on
    again later. Questions come from the data alone (the law's title, the amendment's text), no new AI text.

    Returns (slots, alias). A slot is (key, vote it first stands at, question or None) in the order of that vote: a bill's
    slot is the bill (its question asks the latest vote on the whole, where the first one stood), anything else is its
    vote; a slot with no question (a veto override the law's later vote stands for, a Senate amendment with no text)
    keeps its place in links all the same (ordered). alias: every vote on the whole of a law -> its bill's key."""
    bills = ctx["bill_by_root"]
    votes = sorted(ctx["by_id"].values(), key=lambda v: (v["date"], v["votingNumber"]))
    whole, alias = {}, {}
    for v in votes:
        kind = (v.get("motion") or ("",))[0]
        title = v.get("title") or ""
        if kind == "final" and re.search(r"projek\w*\s+ustaw", title, re.I) and not re.search(r"projek\w*\s+uchwał", title, re.I):
            key = f"bill:{v.get('bill') or title}"
            whole[key] = v   # a later vote on the same bill (a repeated vote) replaces it
            alias[_vid(v)] = key
    final_ids = {_vid(v) for v in whole.values()}
    out, placed = [], set()
    for v in votes:
        kind = (v.get("motion") or ("",))[0]
        title = v.get("title") or ""
        if _vid(v) in alias:
            key = alias[_vid(v)]
            if key in placed:
                continue   # the bill's slot stands where its first vote on the whole did
            last = whole[key]
            law = _law(last, bills)
            placed.add(key)
            out.append((key, v, (last, f"Czy uchwalić ustawę {law}?", _short(law), None, None, None)))
        elif kind == "veto":
            # left out when the same law came back as a new bill, filed after the veto, and was voted on again
            # (passed anew, or vetoed and overridden again): its later vote stands for it
            # the vetoed law by its own full title ("… oraz niektórych innych ustaw" included): amendments of a code
            # often share the short one
            m = re.search(r"ustawy z dnia .*?\d{4} r\.\s+(.*?)\s*\(druk", title)
            law = re.sub(r"\s+", " ", m[1]).strip() if m else _law(v, bills)
            veto_print = min([int(re.match(r"\d+", n)[0]) for n in prints_in_title(title)] or [0])
            later = [f for f in votes if (f["date"], f["votingNumber"]) > (v["date"], v["votingNumber"])
                     and (_vid(f) in final_ids or (f.get("motion") or ("",))[0] == "veto")
                     and _law(f, bills) == law and _root_num(f) > veto_print]
            out.append((_vid(v), v, None if later else
                        (v, f"Czy uchwalić ponownie ustawę {law}, mimo weta Prezydenta?", _short(law), None, None, v["motion"][1])))
        elif kind in ("confidence", "no_confidence") or GOVERNMENT.search(v.get("topic") or ""):
            # the government: the Prime Minister and the cabinet elected, confidence and no-confidence motions,
            # asked in the Sejm's own words
            if kind == "no_confidence":
                what = re.sub(r"\s*\(druk.*$", "", re.sub(r"^Pkt\.\s*\d+\s*", "", title)).strip().rstrip(".")
                what = re.sub(r"^Wniosek o wyrażenie ", "", what)
                if "oraz wybór" in (v.get("topic") or ""):   # constructive: the motion names the new Prime Minister
                    what = re.sub(r"^.*?wyrażenie ", "", v["topic"]).rstrip(".")
                q = f"Czy wyrazić {what}?" if not what.startswith("wotum nieufności Radzie") else f"Czy przyjąć wniosek o wyrażenie {what}?"
                m = re.search(r"([A-ZĄĆĘŁŃÓŚŹŻ][\w-]+ [A-ZĄĆĘŁŃÓŚŹŻ][\w-]+)$", what)   # the minister's name
                short = f"Wotum nieufności: {m[1]}" if m and not what.startswith("wotum nieufności Radzie") else "Wotum nieufności dla rządu"
            else:
                topic = (v.get("topic") or "").strip().rstrip(".")
                q = f"Czy przyjąć {topic[:1].lower()}{topic[1:]}?"
                short = ("Wotum zaufania dla rządu" if kind == "confidence"
                         else "Skład Rady Ministrów" if "członków" in topic else "Wybór Prezesa Rady Ministrów")
            out.append((_vid(v), v, (v, re.sub(r"\bPan(a|i)? ", "", q), short, None, None, (v.get("motion") or (None, None))[1])))
        elif v.get("amendments") and re.search(r"ustawy budżetowej", title, re.I):
            year = (re.search(r"na rok (\d{4})", title) or [None, ""])[1]
            nums = ", ".join(str(a["number"]) for a in v["amendments"])
            many = len(v["amendments"]) > 1
            if v.get("senate"):
                what = f"poprawk{'i' if many else 'ę'} Senatu nr {nums}"
            elif all(a["kind"] == "minority" for a in v["amendments"]):
                what = f"wnios{'ki' if many else 'ek'} mniejszości nr {nums}"
            else:
                what = f"poprawk{'i' if many else 'ę'} nr {nums}"
            text = " ".join(re.sub(r"\s+", " ", (a.get("item") or {}).get("text") or "") or _item_text(v, a) for a in v["amendments"]).strip()
            if len(text) > AMEND_TEXT_MAX:
                text = text[:AMEND_TEXT_MAX].rsplit(" ", 1)[0] + "…"
            if v.get("senate") and not text:   # the Senate's resolution not kept as text: nothing to ask about
                out.append((_vid(v), v, None))
                continue
            by = None if v.get("senate") else (v.get("proposer") or {}).get("label")   # the page names the Senate itself
            if by and by.startswith("("):   # "(nieustalony)": no proposer named
                by = None
            name = re.sub(r"^poprawkę", "poprawka", re.sub(r"^wniosek", "wniosek", what))
            out.append((_vid(v), v, (v, f"Czy przyjąć {what} do budżetu na rok {year}?", f"Budżet {year}: {name}", by, text or None, None)))
    return out, alias


def substantive_labels(ctx):
    """{"S-N": the law or motion named, short}: the votes the search on an MP's page looks through (static/mpsearch.js):
    every vote on the whole of a law, on a veto, on the government (confidence, no confidence, the Prime Minister and the
    cabinet) and on a budget law's amendments, as `long_set` counts them, with no procedural motion among them. The name
    is the set's own ("Kodeks karny", "Budżet 2027: poprawka 4"); a vote with no question there (a veto the law's later
    vote stands for) is named from its law."""
    slots, alias = long_set(ctx)
    bills = ctx["bill_by_root"]
    named = {key: q[2] for key, _v, q in slots if q}
    out = {}
    for key, v, q in slots:
        if q:
            out[_vid(v)] = q[2]
        elif v.get("senate") and re.search(r"ustawy budżetowej", v.get("title") or "", re.I):   # a Senate amendment with no text
            year = (re.search(r"na rok (\d{4})", v["title"]) or [None, ""])[1]
            out[_vid(v)] = f"Budżet {year}: poprawki Senatu" if year else "Budżet: poprawki Senatu"
        else:
            out[_vid(v)] = _short(_law(v, bills))
    for vid, key in alias.items():   # every vote on the whole of a bill: the bill's name
        out[vid] = named.get(key) or out.get(vid) or ""
    return out


def ordered(slots, alias, frozen):
    """The long set's places, as links number them: the frozen order (data/kompas_long_order.json, the set as
    published on 17 December 2026, vote ids) first, each place now holding its slot's question, else None; then every
    later slot, in the order of the vote it first stands at, so a new question only ever comes at the end. A slot
    without a question keeps its place once past the frozen order (it may have been asked before); one at or before
    the frozen order's last vote was never asked. Returns [(key, question or None)]."""
    by_key = {key: item for key, _, item in slots}
    at = lambda vid: tuple(int(x) for x in vid.split("-"))
    out, seen = [], set()
    for vid in frozen:
        key = alias.get(vid, vid)
        out.append((key, None if key in seen else by_key.get(key)))
        seen.add(key)
    last = max((v for v in (by_key.get(alias.get(vid, vid)) for vid in frozen) if v), default=None,
               key=lambda item: (item[0]["date"], item[0]["votingNumber"]))
    since = (last[0]["date"], last[0]["votingNumber"]) if last else ("", 0)
    for key, v, item in slots:
        if key in seen or (item is None and (v["date"], v["votingNumber"]) <= since):
            continue
        out.append((key, item))
        seen.add(key)
    return out


def frozen_order():
    path = DATA / "kompas_long_order.json"
    return json.loads(path.read_text(encoding="utf-8"))["ids"] if path.exists() else []


def _assemble(active, qs, ballots):
    # Sitting clubs, largest first; independents are matched as MPs, not as a club.
    from .clubs import short as club_short
    members = Counter(m.get("club") for m in active.values() if m.get("club") and m.get("club") != "niez.")
    clubs = []
    for club, size in members.most_common():
        ids = [i for i, m in active.items() if m.get("club") == club]
        pos = "".join(line(Counter(b[i] for i in ids if i in b)) for b in ballots)
        clubs.append({"id": club, "name": club_short(club), "size": size, "pos": pos})
    mps = [{"i": i, "n": m["firstLastName"], "c": m.get("club") or "niez.", "d": m.get("districtNum"), "f": female(m["firstLastName"]),
            "pos": "".join(b.get(i, "-") for b in ballots)}
           for i, m in sorted(active.items(), key=lambda x: (polish_key(x[1].get("lastName")), polish_key(x[1]["firstLastName"])))]
    return clubs, mps


def build(ctx, places=None, district_names=None, population=None):
    """(the page's data, the same with the "dla bezrobotnych" set added) or None."""
    doc = load()
    questions, budget = doc.get("questions") or [], doc.get("budget") or []
    if not questions:
        return None
    by_id = ctx["by_id"]
    sample = store.is_sample()
    active = {r["mp"]["id"]: r["mp"] for r in ctx["mp_rows"] if r["mp"].get("active")}
    ai = {root: b.get("ai") for root, b in ctx["bill_by_root"].items()}
    explain = explanations()
    why = stances()

    qs, ballots = [], []
    for q in questions:
        s, n = q["id"].split("-")
        v = by_id.get((int(s), int(n)))
        if not v and sample:
            continue   # the sample (tests/sample) lacks a vote asked since it was made
        if not v:
            raise SystemExit(f"kompas: no vote {q['id']} (data/kompas.json)")
        item, pos = _question(v, q["id"], q["tier"], q["q"], q["short"], q.get("by"), q.get("note"), ai, explain.get(q["id"]))
        item["stances"] = why.get(q["id"])
        qs.append(item)
        ballots.append(pos)

    # a set per sitting: its length number is the sitting's (10 and above, so never one of the lengths 1-9);
    # a vote already asked in the main set keeps that question
    have = {q["id"] for q in qs}
    sets = []
    for doc in sittings():
        ids = []
        for q in doc["questions"]:
            s, n = q["id"].split("-")
            v = by_id.get((int(s), int(n)))
            if not v and sample and q["id"] not in have:
                continue
            ids.append(q["id"])
            if q["id"] in have:
                continue
            if not v:
                raise SystemExit(f"kompas: no vote {q['id']} (data/kompas_sittings/{doc['sitting']}.json)")
            item, pos = _question(v, q["id"], doc["sitting"], q["q"], q["short"], q.get("by"), None, ai, q.get("explain"))
            if q.get("text"):
                item["text"] = q["text"]   # an amendment's own words
            item["stances"] = (doc.get("stances") or {}).get(q["id"])
            have.add(q["id"])
            qs.append(item)
            ballots.append(pos)
        if ids:
            sets.append({"sitting": doc["sitting"], "dates": doc.get("dates") or [], "ids": ids})

    tiers = dict(TIER_SIZES)
    tiers.update({d["sitting"]: len(d["ids"]) for d in sets})
    if budget:
        tiers[BUDGET] = len(budget)   # the budget set: its own length, not nested in the others
    clubs, mps = _assemble(active, qs, ballots)
    main = {"tiers": tiers, "budget": budget, "sittings": sets, "questions": qs, "clubs": clubs, "mps": mps,
            "places": places or {}, "population": population or {}, "districts": district_names or {}}

    # the long set: a separate file (dane/kompas-bezrobotni.json), loaded only when picked; a superset of the
    # main one, so answers carry over (a vote in both is the same question)
    # Links number its questions by place (static/links.js), so a place is kept for good: see ordered(); an empty
    # place is null in "long", its letter in a link ignored
    big_qs, big_ballots, ids = list(qs), list(ballots), []
    for _, entry in ordered(*long_set(ctx), frozen_order()):
        if entry is None:
            ids.append(None)
            continue
        v, q, short, by, text, note = entry
        qid = _vid(v)
        ids.append(qid)
        if qid in have:
            continue
        item, pos = _question(v, qid, LONG, q, short, by, note, ai, None)
        if text:
            item["text"] = text
        big_qs.append(item)
        big_ballots.append(pos)
    clubs, mps = _assemble(active, big_qs, big_ballots)
    asked = sum(1 for i in ids if i)
    big = {**main, "tiers": {**tiers, LONG: asked}, "long": ids, "questions": big_qs, "clubs": clubs, "mps": mps}
    main["tiers"] = {**tiers, LONG: asked}   # the start screen offers it before its file is loaded
    return main, big
