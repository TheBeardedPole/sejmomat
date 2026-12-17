"""Render the static site from data/ into site/."""
import hashlib
import json
import re
import shutil
from collections import Counter, defaultdict
from datetime import date, datetime
from urllib.parse import quote
from functools import cache

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import absences, election, factions, geo, mandates, agenda, analysis, authors, committees, memberships, fillgaps, interests, osr, pending, places, processes, professions, schools, questions, sejmdle, social, speeches, survey, vetoes
from .clubs import NO_CLUB, label as club_label, logo as club_logo_src, logo_class as club_logo_class, short as club_short, slug as club_slug
from .votes import KIND_LABEL, LINE_LABEL, MAJORITY_LABEL, LABEL as VOTE_LABEL, against_recommendation, motion, outcome, url as vote_url
from .facts import facts
from .stats import compute as compute_voting_stats
from .config import DATA, ROOT, SITE, SITE_URL, STATIC, TEMPLATES, TERM, GA_ID
from .i18n import N_, LANGS, polish_key, polish_sort, script_catalog, date_fmt, date_range_fmt, pct_fmt, plural_fmt, translator, ORDINALS
from .acts import bill_changes
from .api_out import write_api
from .model import anchor, law_source, load, print_meta, print_paragraphs, print_text, print_too_big, source_items


def print_url(num):
    """Official page of a print on sejm.gov.pl."""
    return f"https://www.sejm.gov.pl/Sejm{TERM}.nsf/druk.xsp?nr={num}"


def roman(n):
    """A term's number as the Sejm writes it: 10 -> "X"."""
    out = ""
    for value, letters in ((10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= value:
            out += letters
            n -= value
    return out


def act_url(eli):
    """ISAP page of a Dziennik Ustaw position ("DU/2026/524")."""
    _, year, pos = eli.split("/")
    return f"https://isap.sejm.gov.pl/isap.nsf/DocDetails.xsp?id=WDU{year}{int(pos):07d}"


def pdf_url(num, attachment):
    return f"https://api.sejm.gov.pl/sejm/term{TERM}/prints/{num}/{attachment}"


def build_context():
    """Everything the pages are made from, gathered stage by stage. The stages run in this order on purpose:
    several add fields to the rows of earlier ones (the bills' tags, the MPs' speech figures, presence)."""
    mps, clubs, sittings = load()
    stats = analysis.mp_stats(sittings)
    by_id = {(v["sitting"], v["votingNumber"]): v for vs in sittings.values() for v in vs}
    bills = _annotate_votes(sittings, _mp_name_index(mps))
    history, transfers, renames = _club_history(by_id)

    # the 2023 election: votes, place on the list (sejmomat/election.py, data/election_2023.json)
    elections = election.figures(mps.values())
    # seats taken up during the term: whose, and why it fell vacant (sejmomat/mandates.py)
    seat_changes = mandates.figures(mps.values())
    mp_rows = _mp_rows(mps, stats, _signed_by(by_id), history, elections, seat_changes)
    sign_index = authors.name_index(mps)
    bill_rows = _bill_rows(bills, sign_index, history)
    _add_terms(mp_rows)

    club_rows = build_clubs(clubs, mps, by_id, mp_rows)
    adopted, proposers, mp_proposers = build_adopted(by_id)
    bill_by_root = {b["root"]: b for b in bill_rows}
    sejm_consult = _add_bill_documents(bill_rows)
    tags = _add_tags(bill_rows, by_id, bill_by_root)

    bill_of_print = _bill_of_print(bill_by_root)
    club_at = _club_on_day(history)
    sp = _speech_context(mps, clubs, mp_rows, club_rows, bill_by_root, bill_of_print, club_at)
    questions_summary = build_questions(mp_rows, club_rows, club_at)
    mp_standing(mp_rows)
    all_amendments = [v for v in sorted(by_id.values(), key=lambda v: (v["date"], v["votingNumber"]), reverse=True)
                      if v["amendments"]]

    latest = _latest_sitting(sittings, bill_by_root)
    by_proposer = _by_proposer(by_id)
    votes_by_print, decided, sources, printed = _print_index(by_id)
    upcoming, planned, timetable_days, sitting_agendas = _agendas(mp_rows, sittings, bill_of_print, sp)

    committee_rows = build_committees(mp_rows, bill_of_print, bill_by_root)
    membership_events = build_memberships(committee_rows, mp_rows, sittings)
    voting_stats = compute_voting_stats(sittings, mps, club_rows)
    w = _waiting(mps, by_id, bill_rows, bill_by_root, printed, votes_by_print, sources, upcoming, committee_rows,
                 sign_index, history)

    linked = sum(1 for v in by_id.values() for a in v["amendments"] if a["item"])
    total = sum(1 for v in by_id.values() for a in v["amendments"])
    all_votes = sorted(by_id.values(), key=lambda v: (v["date"], v["votingNumber"]))
    absence = _absence_context(all_votes)
    predict = _predict(upcoming, sitting_agendas, w["ai_bills"], all_votes)
    _add_presence(mp_rows, club_rows, all_votes, absence)
    return {
        "absences": {"classes": absence["classes"], "found": absence["found"], "close": absence["close"],
                     "sim": absence["sim"],
                     # clubs as the simulator names them ("Rozwój Plus", not "RozwojPlus")
                     "clubNames": {c: club_short(c) for v in all_votes for c in (v.get("ballots") or {})},
                     "factions": absence["faction_rows"], "factionsChecked": absence["faction_data"]["checked"],
                     "simFactions": {"of": absence["sim_factions"], "names": absence["faction_names"]}},
        "predict": predict,
        "mps": mps, "clubs": clubs, "sittings": sittings, "by_id": by_id,
        # the 41 constituencies with their 2023 lists and candidates (okreg/N.html, okregi.html)
        "districts": election.districts(mps.values(), places.by_district()),
        "election_lists": election.lists(mps.values()),
        "seat_changes": seat_changes,   # whose seat a successor took, why a seat ended (sejmomat/mandates.py)
        "mp_rows": mp_rows, "mp_by_id": {r["mp"]["id"]: r for r in mp_rows}, "top_words": sp["top_words"], "gov_roles": sp["gov_roles"], "gov_people": sp["gov_people"],
        "club_rows": club_rows, "club_slug": club_slug, "professions": profession_table(mp_rows),
        "adopted": adopted, "proposers": proposers, "mp_proposers": mp_proposers,
        "by_proposer": by_proposer,
        "all_amendments": all_amendments, "latest": latest, "latest_sitting": latest["sitting"], "voting_stats": voting_stats, "tag_index": tag_index(bill_rows, by_id, tags), "bill_tags": tags["bills"],
        "transfers": [(pair, n, pair in renames) for pair, n in transfers.most_common()],
        "bills": bill_rows, "bill_by_root": bill_by_root, "sejm_consults": sejm_consult, "speeches_by_mp": sp["by_mp"],
        "speeches_by_bill": sp["by_bill"],
        "coverage": (linked, total),
        "summaries": social.summaries({"by_id": by_id, "bill_by_root": bill_by_root}),
        "printed": set(printed), "printed_list": printed, "upcoming": upcoming, "planned": planned, "timetable_days": timetable_days, "sitting_agendas": sitting_agendas,
        "committee_rows": committee_rows, "membership_events": membership_events, "pending_amendments": w["pending_amendments"], "pending_by_root": w["pending_by_root"],
        "pending_prints": {g["print"] for g in w["pending_amendments"]}, "frozen": w["frozen"], "vetoes": w["veto_data"], "ai_bills": w["ai_bills"], "ai_eligible": w["ai_eligible"], "questions_summary": questions_summary, "fill_gaps": sp["fill_gaps"], "committee_names": {c["code"]: c["name"] for c in committee_rows},
        "votes_by_print": votes_by_print, "decided": decided, "sources": sources,
        "interest_list": [{"id": i["id"], "pl": i["pl"], "en": i["en"]} for i in interests.load()],
        # the prints with a page here as [first, last] runs, for the schedule's links (static/schedule.js)
        "printed_ranges": number_runs(int(p) for p in printed if str(p).isdigit()),
        # the committees of each interest, for the schedule's "my topics" filter (static/schedule.js)
        "interest_committees": {i["id"]: i["committees"] for i in interests.load()},
        "generated": datetime.now(),
    }


def _annotate_votes(sittings, mp_ids):
    """Each vote's outcome, motion, the proposer of its amendments and whether it went against the committee;
    the votes of each bill (root print -> votes)."""
    bills = defaultdict(list)
    for s, votings in sittings.items():
        for v in votings:
            v["outcome"], v["outcome_class"] = outcome(v)
            v["motion"] = motion(v)
            v["proposer"] = proposer(v, mp_ids) if v["amendments"] else None
            v["against_rec"] = against_recommendation(v)
            if v["bill"]:
                bills[v["bill"]].append(v)
    return bills


def _club_history(by_id):
    """Club membership history from the club recorded with each ballot: mp -> [{"club", "from", "to", "votes",
    "rename"}], the moves between clubs counted, and which of them were a club renamed."""
    history = defaultdict(list)  # mp -> [{"club", "from", "to", "votes"}]
    for v in sorted(by_id.values(), key=lambda v: (v["date"], v["votingNumber"])):
        for club, groups in v["ballots"].items():
            for ids in groups.values():
                for mp in ids:
                    h = history[mp]
                    if h and h[-1]["club"] == club:
                        h[-1]["to"] = v["date"]
                        h[-1]["votes"] += 1
                    else:
                        h.append({"club": club, "from": v["date"], "to": v["date"], "votes": 1})
    transfers = Counter(
        (a["club"], b["club"]) for h in history.values() for a, b in zip(h, h[1:])
    )
    # A whole club changing its id at once (PSL -> PSL-TD) is a rename or
    # reorganisation, not MPs switching sides: the old id is gone at the vote
    # where its members first appear under the new one. A group leaving a club
    # that carries on (PiS -> RozwojPlus) is a real switch.
    clubs_at = defaultdict(set)
    for v in by_id.values():
        clubs_at[v["date"]].update(v["ballots"])
    moved_at = defaultdict(Counter)
    for h in history.values():
        for a, b in zip(h, h[1:]):
            moved_at[(a["club"], b["club"])][b["from"]] += 1
    renames = {
        (old_id, new_id) for (old_id, new_id), dates in moved_at.items()
        if (when := dates.most_common(1)[0])[1] >= 5 and old_id not in clubs_at[when[0]]
    }
    for h in history.values():
        for a, b in zip(h, h[1:]):
            b["rename"] = (a["club"], b["club"]) in renames
    return history, transfers, renames


def _signed_by(by_id):
    """mp -> the amendment votes whose amendments they signed."""
    signed = defaultdict(list)
    for v in by_id.values():
        for mp in (v["proposer"] or {}).get("mps", []):
            signed[mp].append(v)
    return signed


def _mp_rows(mps, stats, signed, history, elections, seat_changes):
    """A row per MP who has voted, by surname: turnout, breaks of the club line, clubs, sittings, election, seat."""
    mp_rows = []
    for mp_id, st in stats.items():
        m = mps.get(mp_id, {"id": mp_id, "firstLastName": f"Poseł #{mp_id}", "club": "?"})
        mp_rows.append({
            "mp": m, "eligible": st["eligible"], "cast": st["cast"],
            "turnout": st["cast"] / st["eligible"] if st["eligible"] else 0,
            "rebellions": st["rebellions"], "rebel_count": len(st["rebellions"]),
            "signed": sorted(signed.get(mp_id, []), key=lambda v: v["date"], reverse=True),
            "signed_adopted": sum(1 for v in signed.get(mp_id, []) if v["outcome_class"] == "adopted"),
            "rebel_rate": len(st["rebellions"]) / st["with_line"] if st["with_line"] else 0,
            "clubs": sorted(st["clubs"]),
            "history": history.get(mp_id, []),
            # newest first: {"sitting", "Y", "N", "A", "X", "rebel", "total"}
            "sittings": [{"sitting": s, **{k: c[k] for k in ("Y", "N", "A", "X", "rebel")},
                          "total": c["Y"] + c["N"] + c["A"] + c["X"]}
                         for s, c in sorted(st["sittings"].items(), reverse=True)],
            "switches": sum(1 for h in history.get(mp_id, [])[1:] if not h.get("rename")),
            "election": elections.get(mp_id),
            "mandate": seat_changes.get(mp_id, {}),
        })
    mp_rows.sort(key=lambda r: (polish_key(r["mp"]["firstLastName"].split()[-1]), polish_key(r["mp"]["firstLastName"])))
    return mp_rows


def _bill_rows(bills, sign_index, history):
    """A row per bill voted on, newest first: author, the law it changes, its votes and amendments by author."""
    bill_rows = []
    for root, votings in bills.items():
        meta = print_meta(root) or {}
        amend_votes = [v for v in votings if v["amendments"]]
        by_author = defaultdict(Counter)
        for v in amend_votes:
            for club in v["proposer"]["clubs"]:
                by_author[club][v["outcome_class"]] += 1
        prints = sorted({p for v in votings for p in v["prints"]}, key=lambda p: (len(p), p))
        src = law_source(root, prints)
        bill_rows.append({
            "author": authors.bill_author(meta.get("title"), print_text(root), meta.get("documentDate"),
                                          sign_index, history),
            "law_source": src, "law": bill_changes(print_text(src)) if src else [],
            "root": root, "title": meta.get("title") or votings[0]["agenda"],
            "votings": votings, "amend_count": len(amend_votes),
            "last": max(v["date"] for v in votings),
            "prints": sorted({p for v in votings for p in v["prints"]}, key=lambda p: (len(p), p)),
            # name as tie-break: club sets iterate in a different order each run
            "by_author": sorted(by_author.items(), key=lambda kv: (-sum(kv[1].values()), kv[0])),
        })
    bill_rows.sort(key=lambda b: b["last"], reverse=True)
    return bill_rows


def _add_terms(mp_rows):
    """Terms served: the earlier terms where an MP of the same name and birth
    date sat (the API has them from the III term, 1997, on), and this one."""
    past_path = DATA / "past_terms.json"
    past = json.loads(past_path.read_text(encoding="utf-8")) if past_path.exists() else {}
    sat = defaultdict(set)
    for term, people in past.items():
        for name, born in people:
            sat[(name.strip().lower(), born)].add(int(term))
    for r in mp_rows:
        m = r["mp"]
        r["terms"] = sorted(sat.get(((m.get("firstLastName") or "").strip().lower(), (m.get("birthDate") or "")[:10]), set()) | {TERM})


def _add_bill_documents(bill_rows):
    """What the bills' documents add to their rows: the RCL number, the Sejm's consultation and its survey, the
    OSR, the opinions received. Returns the consultations by root print."""
    # government bills: their number and page at the Government Legislation Centre
    rcl_path = DATA / "rcl.json"
    rcl = json.loads(rcl_path.read_text(encoding="utf-8")) if rcl_path.exists() else {}
    for b in bill_rows:
        b["rcl"] = rcl.get(b["root"])
    # what a government bill says of itself (its OSR: the problem, the solution, the consultations
    # before the Sejm) and the opinions the Sejm received, from the process's stages
    stages = processes.load()
    sejm_consult = load_consultations()
    # the survey's answers, where its results PDF has been read (sejmomat/survey.py): question 2 (is
    # the bill needed?) and 3 (do you accept its solutions?)
    answers = survey.load()
    for c in sejm_consult.values():
        res = answers.get(survey.key(c["number"]))
        c["survey"] = {"respondents": res["respondents"], "needed": survey.support(res, 2),
                       "accepted": survey.support(res, 3)} if res else None
    for b in bill_rows:
        b["sejm_consult"] = sejm_consult.get(b["root"])
        b["osr"] = osr.read(print_text(b["root"]))
        b["opinions"] = [(st["date"], st["name"]) for st in (stages.get(b["root"]) or {}).get("stages", [])
                         if st["name"].startswith("Opinia") or st["name"] == "Wpłynęło stanowisko rządu"]
    return sejm_consult


def _add_tags(bill_rows, by_id, bill_by_root):
    """Tags (data/tags.json): what a bill is about in a few words, written by
    hand; a vote takes its bill's tags and any of its own ("67-50")."""
    tags = load_tags()
    for b in bill_rows:
        b["tags"] = tags["bills"].get(b["root"], [])
    for v in by_id.values():
        v["tags"] = list(dict.fromkeys(tags["votes"].get(f"{v['sitting']}-{v['votingNumber']}", [])
                                       + (bill_by_root[v["bill"]]["tags"] if v["bill"] in bill_by_root else [])))
    return tags


def _bill_of_print(bill_by_root):
    """print number -> the root print of the bill it belongs to, when that bill has a page."""
    def bill_of_print(num):
        root = ((print_meta(num) or {}).get("processPrint") or [num])[0]
        return root if root in bill_by_root else None
    return bill_of_print


def _club_on_day(history):
    def club_at(mp, day):
        """The MP's club on that day, from the clubs recorded with their votes."""
        spells = history.get(mp) or []
        for h in spells:
            if h["from"][:10] <= day <= h["to"][:10]:
                return h["club"]
        before = [h for h in spells if h["from"][:10] <= day]  # between two votes: the club of the earlier one
        return (before[-1] if before else spells[0])["club"] if spells else None
    return club_at


def _speech_context(mps, clubs, mp_rows, club_rows, bill_by_root, bill_of_print, club_at):
    """Speeches in the chamber. Figures and word clouds go into the MP, club
    and bill pages; the lists and texts into dane/wystapienia/ (per MP) and
    dane/debaty/ (per bill), loaded when asked for. Each speech on a bill
    links to the vote that settled the bill at that sitting."""
    en = translator("en")
    settled_at = {}
    for root, b in bill_by_root.items():
        for v in b["votings"]:
            kind = v["motion"][0] if v["motion"] else None
            rank = (kind in ("final", "veto"), kind in ("reject_bill", "reject_senate"), v["votingNumber"])
            key = (root, v["sitting"])
            if key not in settled_at or rank > settled_at[key][0]:
                settled_at[key] = (rank, {"s": v["sitting"], "n": v["votingNumber"], "o": v["outcome_class"],
                                          "l": [v["outcome"], en(v["outcome"])], "yes": v["yes"], "no": v["no"]})
    vote_for = lambda bill, sitting: (settled_at.get((bill, sitting)) or (None, None))[1]

    days = speeches.load()
    speeches_by_mp = speeches.by_mp(days, bill_of_print, vote_for)
    speeches_by_bill = speeches.by_bill(days, bill_of_print, vote_for, club_at)
    speeches_by_point = speeches.by_point(days, club_at)
    videos_by_date = {d["date"]: d["videos"] for d in days}
    vocabulary = speeches.Vocabulary((st["text"] for d in days for st in d["statements"]),
                                     names={p for m in mps.values() for p in m["firstLastName"].replace("-", " ").split()})
    # Uzupełnij słowo (Sejmdle): passages of speeches with words to fill in, one set a day
    fill_gaps = fillgaps.puzzles(days, vocabulary, club_rows, club_at,
                                 {r["mp"]["id"]: r["mp"]["firstLastName"] for r in mp_rows}, date.today())
    # what each speech was under, for numbering agendas published only as planned (agenda.renumber)
    statements_of = defaultdict(list)
    for d in days:
        statements_of[d["sitting"]] += [{"point": st.get("point"), "prints": st.get("prints"), "agenda": st.get("agenda")}
                                         for st in d["statements"]]
    # the words said most in the chamber (the stream's break screens, sejmomat/facts.py): over the
    # term, and at the latest sitting with transcripts; by dictionary form, function words left out
    def most_said(texts, n=40):
        counts = Counter()
        for text in texts:
            for w in speeches.words(text):
                k = vocabulary.key.get(w)
                if k:
                    counts[k] += 1
        return [(vocabulary.form(k), c) for k, c in counts.most_common(n)]
    # MPs in the government, by their latest speech's role (the stream tags them, sejmomat/facts.py)
    gov_roles = speeches.gov_roles(days)
    gov_people = speeches.gov_people(days)
    last_sitting = max((d["sitting"] for d in days if d.get("sitting")), default=None)
    top_words = {"term": [(vocabulary.form(k), c) for k, c in sorted(vocabulary.counts.items(), key=lambda kv: -kv[1])[:40]],
                 "sitting": last_sitting,
                 "sitting_words": most_said(st["text"] for d in days if d.get("sitting") == last_sitting for st in d["statements"])}
    del days

    def speech_figures(items):
        return {
            "spoken": sum(1 for x in items if not x["unspoken"]), "written": sum(1 for x in items if x["unspoken"]),
            "seconds": sum(x["seconds"] or 0 for x in items),
            "topics": Counter((x["topic"], x["bill"]) for x in items if x["topic"] != "—").most_common(5),
        }
    # a club's own name says nothing about what it talks about ("Razem" even
    # came out as "raz"), so it is left out of its cloud and its MPs' clouds
    def club_words(club):
        return re.findall(r"[^\W_]+", f"{club} {clubs.get(club, '')}")

    by_club = defaultdict(list)
    for r in mp_rows:
        mine = speeches_by_mp.get(r["mp"]["id"], [])
        own = (r["mp"].get("firstLastName") or "").split()
        own += [w for club in {h["club"] for h in r["history"]} | {r["mp"].get("club") or ""} for w in club_words(club)]
        r["speeches"] = {**speech_figures(mine), "cloud": vocabulary.cloud([x["text"] for x in mine], exclude=own)}
        for x in mine:
            by_club[club_at(r["mp"]["id"], x["date"])].append((r["mp"]["id"], x))
    for c in club_rows:
        mine = by_club.get(c["id"], [])
        speakers = Counter(mp for mp, _ in mine)
        c["speeches"] = {**speech_figures([x for _, x in mine]),
                         "speakers": speakers.most_common(10),
                         "cloud": vocabulary.cloud([x["text"] for _, x in mine], min_count=10, min_texts=5,
                                                   exclude=club_words(c["id"]))}
    for root, items in speeches_by_bill.items():
        bill_by_root[root]["speeches"] = {
            "count": len(items), "others": sum(1 for x in items if not x["mp"]),
            "by_club": Counter(x["club"] for x in items if x["mp"]).most_common()}
    return {"by_mp": speeches_by_mp, "by_bill": speeches_by_bill, "by_point": speeches_by_point,
            "videos_by_date": videos_by_date, "fill_gaps": fill_gaps, "statements_of": statements_of,
            "gov_roles": gov_roles, "gov_people": gov_people, "top_words": top_words}


def _latest_sitting(sittings, bill_by_root):
    """Latest sitting: figures and the bills decided as a whole (no amendment votes)."""
    last_sitting = max(sittings)
    last_votes = sittings[last_sitting]
    whole = [v for v in last_votes if v["motion"] and v["motion"][0] in ("final", "reject_bill", "reject_senate", "veto")]
    decided_bills = {}
    for v in whole:  # the last vote on the whole bill is the one that settled it
        decided_bills[v["bill"] or v["agenda"]] = v
    latest = {
        "sitting": last_sitting, "votes": last_votes,
        "amendment_votes": [v for v in last_votes if v["amendments"]],
        "adopted_amendments": sum(1 for v in last_votes if v["amendments"] and v["outcome_class"] == "adopted"),
        "against_rec": [v for v in last_votes if v["against_rec"]],
        "bills": [{"v": v, "bill": bill_by_root.get(v["bill"]),
                   "amendment_votes": sum(1 for x in last_votes if x["amendments"] and x["bill"] == v["bill"] and v["bill"])}
                  for v in sorted(decided_bills.values(), key=lambda v: v["votingNumber"])],
    }
    latest["passed"] = sum(1 for b in latest["bills"] if b["v"]["motion"][0] == "final" and b["v"]["passed"])
    return latest


def _by_proposer(by_id):
    """Every amendment vote (adopted or not) by proposer, newest first."""
    by_proposer = defaultdict(list)
    for v in sorted(by_id.values(), key=lambda v: (v["date"], v["votingNumber"]), reverse=True):
        if v["amendments"]:
            for club in sorted(v["proposer"]["clubs"]):
                by_proposer[club].append(v)
    return by_proposer


def _print_index(by_id):
    """Prints: which votings cite them, and which voting decided each item; the prints kept in data/prints/."""
    votes_by_print, decided, sources = defaultdict(list), defaultdict(list), {}
    for v in by_id.values():
        for p in v["prints"]:
            votes_by_print[p].append(v)
        for a in v["amendments"]:
            if a["source"]:
                sources.setdefault(a["source"], {}).setdefault(a["kind"], a["report"])
                decided[(a["source"], anchor(a["kind"], a["number"]))].append(v)
    printed = sorted(
        (p.stem for p in (DATA / "prints").glob("*.json") if not p.stem.startswith("_") and "." not in p.stem),
        key=lambda n: (int(n.split("-")[0]), n),
    )
    return votes_by_print, decided, sources, printed


def _agendas(mp_rows, sittings, bill_of_print, sp):
    """Agendas: the next sitting's, and every past sitting's, their items linked
    to bills, prints and the MPs who present them; a past sitting's items
    also to their speeches and votes (both numbered by agenda item)."""
    mp_ids = {r["mp"]["firstLastName"]: r["mp"]["id"] for r in mp_rows}
    name_re = re.compile("|".join(map(re.escape, sorted(mp_ids, key=len, reverse=True))))

    def link_items(a):
        for g in a["groups"]:
            for item in g["items"]:
                item["bill"] = next((b for b in map(bill_of_print, item["prints"]) if b), None)
                # the process the item's prints belong to, voted on yet or not (sejmomat/interests.py)
                item["root"] = next((((print_meta(p) or {}).get("processPrint") or [p])[0] for p in item["prints"]), None)
                # each note as pieces: (text, MP id when the text is an MP's name)
                item["notes"] = [[(part, mp_ids.get(part)) for part in re.split(f"({name_re.pattern})", note) if part]
                                 for note in item["notes"]]

    upcoming, planned = agenda.upcoming()
    # the planned timetable of that sitting, by day (harmonogram-obrad.html)
    timetable_days = agenda.timetable_days(upcoming["number"]) if upcoming else []
    if upcoming:
        link_items(upcoming)
    sitting_agendas = {}
    for s, a in agenda.by_sitting().items():
        if s not in sittings:
            continue   # no votes yet: the sitting has no page
        # numbered as the votes and speeches were, when the published agenda is the planned one
        a = agenda.renumber(a, sittings[s], sp["statements_of"][s])
        link_items(a)
        votes_at = defaultdict(list)
        for v in sittings[s]:
            point = re.match(r"\s*Pkt\.?\s*(\d+)", v.get("title") or "")
            if point:
                votes_at[point[1]].append(v)
        for g in a["groups"]:
            for item in g["items"]:
                item["votes"] = votes_at.get(item["n"], [])
                item["speakers"] = sp["by_point"].get((s, item["n"]), [])
                item["clips"] = speeches.item_clips(item["speakers"], sp["videos_by_date"])
                # each speech's clip as "video,start,stop" (seconds), the videos
                # listed once per item: the full address for every speaker would
                # make a sitting's page a good deal larger
                item["clip_bases"] = []
                for x in item["speakers"]:
                    x["c"] = None
                    if x["clip"]:
                        base, query = x["clip"].split("?", 1)
                        q = dict(part.split("=", 1) for part in query.split("&"))
                        if base not in item["clip_bases"]:
                            item["clip_bases"].append(base)
                        x["c"] = f"{item['clip_bases'].index(base)},{int(q['start']) // 1000},{int(q['stop']) // 1000}"
        sitting_agendas[s] = a
    return upcoming, planned, timetable_days, sitting_agendas


def _waiting(mps, by_id, bill_rows, bill_by_root, printed, votes_by_print, sources, upcoming, committee_rows,
             sign_index, history):
    """What is waiting: amendments no vote has dealt with yet, and bills held up
    before the second reading (sejmomat/pending.py, from the processes' stages); the President's vetoes; the
    AI summaries. Adds the pending prints to `sources`, the veto and the AI summary to the bills' rows."""
    procs = processes.load()
    agenda_prints = {p for g in (upcoming or {}).get("groups", []) for item in g["items"] for p in item["prints"]}
    # a print counts as voted on when a vote cites it or its amendments were matched to a vote
    # (an additional report "NNNN-A" is often not cited)
    pending_amendments = pending.amendments(printed, set(votes_by_print) | set(sources), procs, agenda_prints)
    names = {c["code"]: c["name"] for c in committee_rows}

    def lead_club(p):
        """An MPs' bill's club: of the MP named as the sponsors' representative,
        else of the first signatory."""
        text = print_text(p["number"])
        lead = authors.representative(text, mps)
        if lead is None:
            a = authors.bill_author(p["title"], text, p["submitted"], sign_index, history)
            lead = a["mps"][0] if a and a["mps"] else None
        return authors.club_on(history.get(lead), p["submitted"] or "9999") if lead else None

    frozen = pending.frozen(procs, names, lead_club)
    frozen["committees"] = pending.committees(frozen["bills"], committees.load(), names)
    # the President's vetoes, his reasons and the votes to pass the laws again (sejmomat/vetoes.py)
    veto_data = vetoes.build(procs, by_id.values(), bill_by_root, today=date.today())
    for x in veto_data["vetoes"]:
        if x["bill"]:
            x["bill"]["veto"] = x
    # plain-language summaries of bills written by a language model from the bill's print, kept
    # apart from the data and labelled as such: listed on ai/, linked from the bill's page
    # (data/ai/bills.json: {root: {"summary", "points", "who", "model", "date"}})
    ai_path = DATA / "ai" / "bills.json"
    ai_bills = json.loads(ai_path.read_text(encoding="utf-8")) if ai_path.exists() else {}
    for b in bill_rows:
        b["ai"] = ai_bills.get(b["root"])
    ai_eligible = ai_requestable(bill_by_root, ai_bills)
    pending_by_root = defaultdict(list)
    for g in pending_amendments:
        pending_by_root[g["root"]].append(g)
        sources.setdefault(g["print"], {}).setdefault(g["kind"], g["report"])   # print pages list them too
    return {"pending_amendments": pending_amendments, "pending_by_root": pending_by_root, "frozen": frozen,
            "veto_data": veto_data, "ai_bills": ai_bills, "ai_eligible": ai_eligible}


def _absence_context(all_votes):
    """Who did not vote: away, or in the hall without voting; and the votes they would have turned
    with their club (sejmomat/absences.py, "Gdyby wszyscy byli"); the clubs' factions (sejmomat/factions.py)."""
    absence_classes = absences.classify(all_votes, absences.cannot_vote())
    absence_found = absences.decided(all_votes, absence_classes)
    absence_close = absences.close(all_votes, absence_classes)
    # the page's simulator: every vote it lists, with its rule and who did not vote and why (the ballots
    # themselves the browser reads from dane/glosy/<sitting>.json)
    sim_votes = {}
    for v in [d["vote"] for d in absence_found] + [c["vote"] for c in absence_close]:
        key = f"{v['sitting']}-{v['votingNumber']}"
        if key not in sim_votes:
            got = absence_classes.get((v["sitting"], v["votingNumber"]), {})
            sim_votes[key] = {"s": v["sitting"], "n": v["votingNumber"], "date": v["date"][:16], "title": v.get("agenda") or v["title"],
                              "topic": (v.get("topic") or "").strip().rstrip("."), "rule": v["majorityType"], "need": v["majorityVotes"],
                              "outcome": v.get("outcome"), "hall": sorted(mp for mp, k in got.items() if k == "hall"),
                              "left": sorted(mp for mp, k in got.items() if k == "left"),
                              "cannot": sorted(mp for mp, k in got.items() if k == "cannot")}
    # factions within clubs by party, present or past (sejmomat/factions.py, data/parties.json): how each votes
    # against the rest of its club, and who is in which for the simulator
    faction_data = factions.load()
    faction_rows = factions.cohesion(all_votes, faction_data)
    sim_factions = {mp: [club, key] for mp, (club, key) in faction_data["of"].items()}
    faction_names = {f["key"]: f["name"] for c in faction_data["clubs"].values() for f in c["factions"]}
    return {"classes": absence_classes, "found": absence_found, "close": absence_close,
            "sim": sorted(sim_votes.values(), key=lambda x: (x["date"], x["n"]), reverse=True),
            "faction_data": faction_data, "faction_rows": faction_rows, "sim_factions": sim_factions,
            "faction_names": faction_names}


def _predict(upcoming, sitting_agendas, ai_bills, all_votes):
    """Predictions (przewiduj.html, static/predict.js): the upcoming sitting's bills to predict, and the final
    votes of the last months, so a prediction kept in the reader's browser can be checked against its result."""
    predict_items = []

    def predict_from(sitting_no, agenda_of, done):
        for g in agenda_of["groups"]:
            for item in g["items"]:
                if not item.get("prints") or not item.get("root"):
                    continue
                text = item.get("text") or ""
                low = text.lower()
                rule = "THREE_FIFTHS" if ("weto" in low or "ponownego rozpatrzenia" in low or "ponowne rozpatrzenie" in low) else "SIMPLE_MAJORITY"
                ai = ai_bills.get(item["root"]) or {}
                predict_items.append({"root": item["root"], "sitting": sitting_no, "done": done, "n": item["n"], "title": text,
                                      "prints": item["prints"], "rule": rule,
                                      "ai": ai.get("summary") if ai.get("summary") and not ai.get("insufficient") else None})

    # the upcoming sitting's items, and the last finished sitting's (so a prediction is still there to compare
    # once its vote is in and the next agenda is out)
    if upcoming:
        predict_from(upcoming["number"], upcoming, False)
    finished = [n for n in sitting_agendas if not upcoming or n < upcoming["number"]]
    if finished:
        predict_from(max(finished), sitting_agendas[max(finished)], True)
    # a bill's result: its vote on the whole at the sitting it was predicted for (not an earlier motion to reject,
    # where "za" was against the bill), keyed "<sitting>:<root>"
    wanted = {(i["sitting"], str(i["root"])) for i in predict_items}
    predict_results = {}
    for v in all_votes:
        key = (v["sitting"], str(v.get("bill")))
        if key in wanted and v.get("ballots") and "całością" in (v.get("topic") or "").lower():
            predict_results[f"{key[0]}:{key[1]}"] = {"s": v["sitting"], "n": v["votingNumber"], "date": v["date"][:10], "rule": v["majorityType"],
                                                     "need": v["majorityVotes"], "yes": v["yes"], "no": v["no"], "abstain": v["abstain"],
                                                     "topic": (v.get("topic") or "").strip()}
    return {"sitting": upcoming["number"] if upcoming else None, "dates": upcoming["dates"] if upcoming else [],
            "items": predict_items, "results": predict_results}


def _add_presence(mp_rows, club_rows, all_votes, absence):
    """Each MP's absences and time in the hall without voting, and how many results they (or a club) decided."""
    mp_presence, club_presence = absences.presence(all_votes, absence["classes"])
    mp_decided, club_decided = absences.tally(absence["found"])
    for r in mp_rows:
        p, dcd = mp_presence.get(r["mp"]["id"], {}), mp_decided.get(r["mp"]["id"], {})
        # absences include leaving the hall partway through a block ("left", counted on its own too)
        r["absent"], r["in_hall"], r["left"] = p.get("absent", 0) + p.get("left", 0), p.get("hall", 0), p.get("left", 0)
        r["decided_absent"], r["decided_hall"] = dcd.get("absent", 0), dcd.get("hall", 0)
    for c in club_rows:
        dcd = club_decided.get(c["id"], {})
        c["decided_absent"], c["decided_hall"] = dcd.get("absent", 0), dcd.get("hall", 0)


# Club names as written in reports ("KP Koalicja Obywatelska", "KP PSL –
# Trzecia Droga") -> club ids used in voting records. Order matters.
CLUB_ALIASES = [
    (r"Polska\s*2050\W*Trzecia", "Polska2050-TD"),
    (r"Polska\s*2050", "Polska2050"),
    (r"PSL", "PSL-TD"),
    (r"\bKO\b|Koalicj\w* Obywatelsk", "KO"),
    (r"PiS|Prawo i Sprawiedliwość", "PiS"),
    (r"Lewic", "Lewica"),
    (r"Konfederacj[a-ząę]*\s*Koron", "Konfederacja_KP"),
    (r"Konfederacj", "Konfederacja"),
    (r"Razem", "Razem"),
    (r"Centrum", "Centrum"),
    (r"Rozw[oó]j", "RozwojPlus"),
    (r"Demokracj", "Demokracja"),
    (r"Kukiz", "Kukiz15"),
    (r"Republikan", "Republikanie"),
]
_MP_NAME_RE = re.compile(r"([A-ZĄĆĘŁŃÓŚŹŻ])\.\s*(?:[A-ZĄĆĘŁŃÓŚŹŻ]\.\s*)*([A-ZĄĆĘŁŃÓŚŹŻ][\w-]+)")


def _mp_name_index(mps):
    """(first initial, surname part) -> [MP ids], for resolving "poseł M. Horała".

    Every capitalised part after the first name is indexed, so compound
    surnames ("Wojciechowska van Heukelom", "Dąbkowska-Banaszek") resolve.
    """
    index = defaultdict(list)
    for m in mps.values():
        parts = (m.get("firstLastName") or "").split()
        for part in parts[1:]:
            if part[:1].isupper():
                index[(parts[0][0], part)].append(m["id"])
    return index


def _club_at(v, mp_id):
    return next((c for c, groups in v["ballots"].items() if any(mp_id in ids for ids in groups.values())), None)


def proposer(v, mp_ids):
    """Who proposed what a voting decided, from the signatories of every
    amendment it covers: {"label", "clubs": set, "mps": [ids]}.

    Clubs are written as such ("KP PiS") or derived from the MPs who signed
    (minority motions), using each MP's club at the time of the vote.
    """
    if v["senate"]:
        return {"label": N_("Senat"), "clubs": {"Senat"}, "mps": []}
    authors = [x for a in v["amendments"] if a["item"] for x in a["item"]["authors"]]
    if not authors:
        return {"label": N_("(nieustalony)"), "clubs": {"(nieustalony)"}, "mps": []}
    clubs, mps, other = set(), [], []
    for piece in re.split(r",\s*", ", ".join(authors)):
        club = None
        if re.match(r"(KP|KKP|KK|Koło|Klub)\b", piece):
            club = next((cid for pat, cid in CLUB_ALIASES if re.search(pat, piece)), None)
        elif m := _MP_NAME_RE.search(piece):
            candidates = mp_ids.get((m[1], m[2]), [])
            # prefer the namesake who took part in this vote
            present = [i for i in candidates if _club_at(v, i)]
            mp = (present or candidates or [None])[0]
            if mp is not None:
                if mp not in mps:
                    mps.append(mp)
                club = _club_at(v, mp)
        if club:
            clubs.add(club)
        elif piece.strip() and piece.strip() not in other:
            other.append(piece.strip())
    if not clubs:
        # unresolved: keep the text, e.g. "Rada Ministrów" (leftovers next to
        # resolved clubs are fragments of comma-containing club names)
        clubs = {", ".join(other) or ", ".join(dict.fromkeys(authors))}
    return {"label": " + ".join(sorted(clubs)), "clubs": clubs, "mps": mps}


def build_adopted(by_id):
    """(adopted amendment votings newest first, per-proposer tallies, per-MP tallies).

    Each club among a voting's proposers is credited once for that voting,
    so joint proposals count for every club involved.
    """
    adopted, tally, mp_tally = [], defaultdict(Counter), defaultdict(Counter)
    for v in sorted(by_id.values(), key=lambda v: v["date"], reverse=True):
        if not v["amendments"]:
            continue
        who = v["proposer"]
        for club in who["clubs"]:
            tally[club][v["outcome_class"]] += 1
        for mp in who["mps"]:
            mp_tally[mp][v["outcome_class"]] += 1
        if v["outcome_class"] == "adopted":
            adopted.append({"v": v, "proposer": who["label"]})
    def rows(t):
        return sorted(
            ({"name": k, "adopted": c["adopted"], "voted": c["adopted"] + c["rejected"]} for k, c in t.items()),
            key=lambda r: (r["name"] == "(nieustalony)", -r["voted"], str(r["name"])),
        )
    return adopted, rows(tally), rows(mp_tally)


def tag_index(bill_rows, by_id, tags):
    """[{"tag", "slug", "bills": [bill row], "votes": [vote tagged on its own]}]
    by number of bills, then name."""
    out = {}
    for b in bill_rows:
        for t in b["tags"]:
            out.setdefault(t, {"tag": t, "slug": tag_slug(t), "bills": [], "votes": []})["bills"].append(b)
    for key, ts in tags["votes"].items():
        s, n = (int(x) for x in key.split("-"))
        v = by_id.get((s, n))
        for t in ts:
            if v:
                out.setdefault(t, {"tag": t, "slug": tag_slug(t), "bills": [], "votes": []})["votes"].append(v)
    return sorted(out.values(), key=lambda x: (-len(x["bills"]) - len(x["votes"]), x["tag"]))


def agenda_json(a, bill_by_root, printed):
    """A sitting's agenda for the live votes panel (static/live.js): {item
    number: [text, bill page root or "", [prints], committee report, additional
    report]}, short. The reports (print numbers with a page here, or "") hold
    the minority motions and the amendments a vote names ("wniosek mniejszości
    5", "poprawka 3")."""
    out = {}
    for g in a["groups"]:
        for item in g["items"]:
            text = f"{item['kind']} {item['rest']}".strip()
            reports = [p for p in item["prints"] if p in printed and "prawozdanie" in ((print_meta(p) or {}).get("title") or "")]
            report = next((p for p in reports if not (print_meta(p) or {}).get("title", "").startswith("Dodatkowe")), "")
            extra = next((p for p in reports if (print_meta(p) or {}).get("title", "").startswith("Dodatkowe")), "") \
                or next((f"{p}-A" for p in item["prints"] if f"{p}-A" in printed), "")
            out[item["n"]] = [text if len(text) <= 240 else text[:237].rsplit(" ", 1)[0] + "…",
                              item.get("bill") if item.get("bill") in bill_by_root else "", item["prints"], report, extra]
    return out


def groupby_consecutive(items, attr):
    """Like groupby, but only merges neighbours (agenda items recur in a sitting)."""
    out = []
    for it in items:
        key = it.get(attr)
        if out and out[-1][0] == key:
            out[-1][1].append(it)
        else:
            out.append((key, [it]))
    return out


TAGS = DATA / "tags.json"


def load_tags():
    """{"bills": {root print: [tag]}, "votes": {"sitting-number": [tag]}}."""
    data = json.loads(TAGS.read_text(encoding="utf-8")) if TAGS.exists() else {}
    return {"bills": data.get("bills") or {}, "votes": data.get("votes") or {}}


def tag_slug(tag):
    """A tag's page name: lower case, Polish letters plain, words joined by "-"."""
    plain = tag.lower().translate(str.maketrans("ąćęłńóśźż", "acelnoszz"))
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-") or "temat"


ANSWER_DAYS = 21   # a minister's deadline for answering an interpellation or a written question
QUESTIONS_SHOWN = 100   # on an MP's page; the rest load on request


STANDING_TIERS = (1, 5, 10, 20)   # "TOP 1%" … "TOP 20%" on the MP cards


def mp_standing(mp_rows):
    """Where an MP stands among the sitting MPs on turnout, speeches and
    questions: r["standing"] = {measure: 1, 5, 10 or 20} for the smallest
    "top N%" the MP is in. Ties count against the MP (30 MPs at 100% turnout
    are each in the top 30/460, not the top 1/460), so no tier overstates."""
    pool = [r for r in mp_rows if r["mp"].get("active")]
    measures = {"turnout": lambda r: r["turnout"],
                "speeches": lambda r: (r["speeches"].get("spoken") or 0) + (r["speeches"].get("written") or 0),
                "questions": lambda r: len(r["questions"])}
    for r in mp_rows:
        r["standing"] = {}
    for name, value in measures.items():
        values = [value(r) for r in pool]
        for r in mp_rows:
            v = value(r)
            if not v or not values:
                continue
            share = sum(1 for x in values if x >= v) / len(values)
            tier = next((t for t in STANDING_TIERS if share <= t / 100), None)
            if tier:
                r["standing"][name] = tier


def build_questions(mp_rows, club_rows, club_at):
    """Interpellations and written questions: each MP's (co-signed ones count
    for every signer), each club's (by the MP's club on the day), and how each
    recipient (minister) answers. Adds "questions" and "q_stats" to MP rows
    and "questions" to club rows; returns the term's summary."""
    data = questions.load()
    today = date.today()
    by_id = {r["mp"]["id"]: r for r in mp_rows}
    for r in mp_rows:
        r["questions"] = []
    clubs = defaultdict(lambda: {"int": 0, "zap": 0, "askers": Counter(), "to": Counter()})
    recipients = defaultdict(lambda: {"received": 0, "answered": 0, "days": [], "late": 0, "prolonged": 0, "overdue": 0})
    items = []
    for kind, short in questions.KINDS.items():
        for q in data.get(kind, []):
            when = q["sent"] or q["received"]
            ok = questions.answered(q)
            item = {"kind": short, "num": q["num"], "title": q["title"], "to": q["to"], "date": when,
                    "cosigned": len(q["from"]) > 1,
                    "answered": ok, "days": questions.days_to_answer(q), "web": q["web"],
                    "late": any(v > 0 for v in q["late"].values()),
                    "prolonged": any(r["prolongation"] for r in q["replies"]),
                    # no answer, and the deadline is past
                    "overdue": not ok and bool(when) and (today - date.fromisoformat(when)).days > ANSWER_DAYS}
            items.append(item)
            for mp in q["from"]:
                if mp in by_id:
                    by_id[mp]["questions"].append(item)
            for club in {club_at(mp, when) for mp in q["from"] if when} - {None}:
                clubs[club][short] += 1
                clubs[club]["to"].update(q["to"])
                clubs[club]["askers"].update(mp for mp in q["from"] if club_at(mp, when) == club)
            for name in q["to"]:
                t = recipients[name]
                t["received"] += 1
                t["answered"] += ok
                if item["days"] is not None:
                    t["days"].append(item["days"])
                t["late"] += q["late"].get(name, 0) > 0
                t["prolonged"] += item["prolonged"]
                t["overdue"] += item["overdue"]

    def median(xs):
        xs = sorted(xs)
        return xs[len(xs) // 2] if xs else None

    for r in mp_rows:
        mine = sorted(r["questions"], key=lambda i: (i["date"] or "", i["num"]), reverse=True)
        r["questions"] = mine
        r["q_stats"] = {"int": sum(1 for i in mine if i["kind"] == "int"), "zap": sum(1 for i in mine if i["kind"] == "zap"),
                        "answered": sum(1 for i in mine if i["answered"]), "late": sum(1 for i in mine if i["late"]),
                        "overdue": sum(1 for i in mine if i["overdue"]),
                        "sole": sum(1 for i in mine if not i["cosigned"]),
                        "median": median([i["days"] for i in mine if i["days"] is not None])}
    # where each MP stands: rank by how many questions (ties share a rank), and the middle MP
    totals = sorted((len(r["questions"]) for r in mp_rows), reverse=True)
    first_at = {}
    for place, n in enumerate(totals, 1):
        first_at.setdefault(n, place)
    for r in mp_rows:
        r["q_stats"]["rank"] = first_at[len(r["questions"])]
    mp_median = median(totals)
    for c in club_rows:
        q = clubs.get(c["id"])
        c["questions"] = q and {"int": q["int"], "zap": q["zap"],
                                "askers": [(by_id[mp], n) for mp, n in q["askers"].most_common(10) if mp in by_id],
                                "to": q["to"].most_common(8)}
    return {
        "int": sum(1 for i in items if i["kind"] == "int"), "zap": sum(1 for i in items if i["kind"] == "zap"),
        "answered": sum(1 for i in items if i["answered"]), "total": len(items),
        "late": sum(1 for i in items if i["late"]), "overdue": sum(1 for i in items if i["overdue"]),
        "median": median([i["days"] for i in items if i["days"] is not None]),
        "recipients": sorted(({"name": n, **t, "median": median(t["days"])} for n, t in recipients.items()),
                             key=lambda t: -t["received"]),
        "clubs": sorted(((c, clubs[c["id"]]["int"], clubs[c["id"]]["zap"]) for c in club_rows if c["id"] in clubs),
                        key=lambda x: -(x[1] + x[2])),
        "top": sorted(mp_rows, key=lambda r: -(r["q_stats"]["int"] + r["q_stats"]["zap"]))[:20],
        "deadline": ANSWER_DAYS, "mp_median": mp_median, "mps": len(mp_rows),
        "none": sum(1 for r in mp_rows if not r["questions"]),
    }


COMMITTEE_TYPE = {"STANDING": N_("stała"), "EXTRAORDINARY": N_("nadzwyczajna"), "INVESTIGATIVE": N_("śledcza")}


def build_committees(mp_rows, bill_of_print, bill_by_root):
    """Committees with their members (chairs first), meetings held (newest
    first) and planned, and the bills discussed. Adds "committees" to every MP
    row and "committee_meetings" to the bills discussed in committee."""
    path = DATA / "committees.json"
    listed = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    meetings = committees.load()
    by_id = {r["mp"]["id"]: r for r in mp_rows}
    for r in mp_rows:
        r["committees"] = []

    def rank(function):
        f = function or ""
        return 0 if f.startswith("przewodnicz") else 1 if f.startswith("zastęp") else 2

    rows, seen = [], {}
    for c in listed:
        code, ms = c["code"], meetings.get(c["code"], [])
        for m in ms:
            # each line's bills, so a bill's page can quote the line about it
            m["bill_lines"] = {}
            for _, text in m["agenda"]:
                for group in committees._PRINTS_RE.findall(text):
                    for num in re.findall(r"\d+(?:-[A-Z])?", group):
                        bill = bill_of_print(num)
                        if bill:
                            m["bill_lines"].setdefault(bill, text)
        members = sorted(((by_id[x["id"]], x["function"]) for x in c["members"] if x["id"] in by_id),
                         key=lambda rf: (rank(rf[1]), rf[0]["mp"]["firstLastName"].split()[-1]))
        for r, function in members:
            r["committees"].append({"code": code, "name": c["name"], "function": function})
        held = [m for m in reversed(ms) if m["status"] == "FINISHED"]
        bills = Counter(b for m in held for b in m["bill_lines"])
        rows.append({"code": code, "name": c["name"], "type": COMMITTEE_TYPE.get(c["type"], c["type"]),
                     "members": members, "held": held, "planned": sorted((m for m in ms if m["status"] != "FINISHED"), key=lambda m: (m["date"], m["start"] or "")),
                     "bills": [(bill_by_root[b], n) for b, n in bills.most_common()]})
        # a joint meeting is listed under every committee; on a bill's page once
        for m in held:
            key = (m["date"], m["start"], frozenset([code, *m["joint"]]))
            for b in m["bill_lines"]:
                if (b, key) not in seen:
                    seen[(b, key)] = True
                    bill_by_root[b].setdefault("committee_meetings", []).append((code, m))
    for b in bill_by_root.values():
        b.get("committee_meetings", []).sort(key=lambda cm: (cm[1]["date"], cm[1]["start"] or ""), reverse=True)
    for r in mp_rows:
        r["committees"].sort(key=lambda x: (rank(x["function"]), polish_key(x["name"])))
    rows.sort(key=lambda c: ({"stała": 0, "nadzwyczajna": 1, "śledcza": 2}.get(c["type"], 3), polish_key(c["name"])))
    return rows


def build_memberships(committee_rows, mp_rows, sittings):
    """Who joined and left each committee, from the Presidium's motions
    (sejmomat/memberships.py). Adds "changes", "former" and a start date per
    member ("joined") to each committee row, "membership" (the motion it
    adopted) to its vote, and to each MP row "since" and "since_vote" to its
    current committees and "former_committees" (_mp_committee_history).
    Returns the motions, newest first, MP ids replaced by MP rows."""
    listed = json.loads((DATA / "committees.json").read_text(encoding="utf-8"))
    events, spans = memberships.load()
    events, per = memberships.for_site(events, spans, listed)
    by_id = {r["mp"]["id"]: r for r in mp_rows}
    names = {c["code"]: c["name"] for c in committee_rows}
    votes = {(v["sitting"], v["votingNumber"]): v for vs in sittings.values() for v in vs}
    _mp_committee_history(events, per, by_id, names, votes)
    for ev in events:
        for part in ev["committees"]:
            part["add"] = [by_id[m] for m in part["add"] if m in by_id]
            part["drop"] = [by_id[m] for m in part["drop"] if m in by_id]
            part["current"] = names.get(part["code"])   # its name now, if it still sits
        ev["n_add"] = sum(len(p["add"]) for p in ev["committees"] if not p.get("initial"))
        ev["n_drop"] = sum(len(p["drop"]) for p in ev["committees"])
        ev["initial"] = all(p.get("initial") for p in ev["committees"])
        if ev["vote"] and ev["vote"] in votes:
            votes[ev["vote"]]["membership"] = ev
    for c in committee_rows:
        m = per.get(c["code"], {"changes": [], "joined": {}, "former": []})
        c["changes"] = m["changes"]
        c["joined"] = m["joined"]
        c["former"] = [(by_id[mp], a, b) for mp, a, b in m["former"] if mp in by_id]
    return list(reversed(events))


def _mp_committee_history(events, per, by_id, names, votes):
    """Each MP's memberships with the vote that began and ended them: "since" and "since_vote" on the current
    committees (the API's list, the truth for today), and "former_committees": [{"code", "name", "from",
    "from_vote", "to", "to_vote"}], the latest end first ("to" None: ended without a motion, as when the MP
    joined the government). A vote is the Sejm's vote adopting the motion; None for the two never voted on."""
    vote_of = {}   # (committee, MP, date, "add" or "drop") -> the vote
    for ev in events:
        v = votes.get(ev["vote"]) if ev["vote"] else None
        for part in ev["committees"]:
            for side in ("add", "drop"):
                for mp in part[side]:
                    vote_of[(part["code"], mp, ev["date"], side)] = v
    for mp, r in by_id.items():
        r["former_committees"] = []
        for c in r["committees"]:
            since = per.get(c["code"], {}).get("joined", {}).get(mp)
            c["since"], c["since_vote"] = since, vote_of.get((c["code"], mp, since, "add"))
    for code, m in per.items():
        for mp, start, end in m["former"]:
            if mp in by_id:
                by_id[mp]["former_committees"].append({
                    "code": code, "name": names.get(code, code), "from": start, "to": end,
                    "from_vote": vote_of.get((code, mp, start, "add")),
                    "to_vote": vote_of.get((code, mp, end, "drop")) if end else None})
    for r in by_id.values():
        r["former_committees"].sort(key=lambda f: (f["to"] or "9999", f["from"] or ""), reverse=True)


def build_clubs(clubs, mps, by_id, mp_rows):
    """Per-club cohesion, effectiveness, agreement with other clubs, members."""
    stats = defaultdict(lambda: {"votes": 0, "shares": [], "split": [], "rebellions": 0, "lined": 0,
                                 "decided": 0, "won": 0, "first": None, "last": None,
                                 "sittings": defaultdict(Counter)})
    agree = defaultdict(Counter)  # (a, b) -> {"same": n, "both": n}
    for v in sorted(by_id.values(), key=lambda v: v["date"]):
        lines = {}
        for club, c in v["clubs"].items():
            if club in NO_CLUB:
                continue
            st = stats[club]
            st["votes"] += 1
            st["first"] = st["first"] or v["date"]
            st["last"] = v["date"]
            voted = c["Y"] + c["N"] + c["A"]
            # per sitting: votes, the club's line in them, ballots cast and not cast
            here = st["sittings"][v["sitting"]]
            here.update({"votes": 1, "cast": voted, "X": c["X"], "rebels": len(c["rebels"])})
            if voted >= analysis.MIN_CLUB_VOTERS:
                st["shares"].append(c["share"])
                here[c["line"] or "split"] += 1
                if not c["line"]:
                    st["split"].append(v)
            st["rebellions"] += len(c["rebels"])
            if c["line"]:   # ballots cast where the club had a line: the base of its share of breaks
                st["lined"] += voted
            if c["line"] in ("Y", "N"):
                st["decided"] += 1
                st["won"] += (c["line"] == "Y") == v["passed"]
            if c["line"]:
                lines[club] = c["line"]
        for a in lines:
            for b in lines:
                if a != b:
                    agree[(a, b)]["both"] += 1
                    agree[(a, b)]["same"] += lines[a] == lines[b]
    rows = []
    for club, st in stats.items():
        others = sorted(
            ({"club": b, "rate": c["same"] / c["both"], "both": c["both"]}
             for (a, b), c in agree.items() if a == club and c["both"] >= 20),
            key=lambda x: -x["rate"],
        )
        members = sorted(
            (r for r in mp_rows if r["mp"].get("club") == club and r["mp"].get("active")),
            key=lambda r: r["mp"]["firstLastName"].split()[-1],
        )
        # MPs who voted as members of the club but are not in it now
        current = {id(r) for r in members}
        former = sorted(
            (r for r in mp_rows if id(r) not in current and any(h["club"] == club for h in r["history"])),
            key=lambda r: r["mp"]["firstLastName"].split()[-1],
        )
        rows.append({
            "id": club, "slug": club_slug(club), "name": clubs.get(club, club_label(club)),
            "votes": st["votes"], "first": st["first"], "last": st["last"],
            "cohesion": sum(st["shares"]) / len(st["shares"]) if st["shares"] else 0,
            "split": st["split"], "rebellions": st["rebellions"],
            "rebel_rate": st["rebellions"] / st["lined"] if st["lined"] else 0,
            "effectiveness": st["won"] / st["decided"] if st["decided"] else 0,
            "agreement": others, "members": members, "former": former,
            # newest first: {"sitting", "votes", "Y", "N", "A", "split", "cast", "X", "rebels"}
            "sittings": [{"sitting": s, **{k: c[k] for k in ("votes", "Y", "N", "A", "split", "cast", "X", "rebels")}}
                         for s, c in sorted(st["sittings"].items(), reverse=True)],
            "current": club in clubs,
        })
    rows.sort(key=lambda r: (not r["current"], -len(r["members"]), r["id"]))
    return rows


def number_runs(numbers):
    """[[first, last], ...] for the numbers' consecutive runs: [1, 2, 3, 7] -> [[1, 3], [7, 7]]."""
    runs = []
    for n in sorted(set(numbers)):
        if runs and runs[-1][1] + 1 == n:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return runs


def sitting_name(lang):
    def name(n, long=False):
        if lang == "pl":
            return f"{n}. posiedzenie Sejmu" if long else f"{n}. posiedzenie"
        return f"Sejm sitting {n}" if long else f"Sitting {n}"
    return name


def asset_version():
    """Content version of the shared stylesheet and script.

    Pages load them as "static/app.js?v=<this>". The host's CDN keeps scripts
    and styles for a while (and once kept them for a week), so without a
    version in the address visitors could get an old script long after a
    deploy. Changing any of them changes the address in every page.
    """
    digest = hashlib.sha256()
    for name in ("style.css", "app.js", "analytics.js"):   # app.js loads analytics.js with its version
        digest.update((STATIC / name).read_bytes())
    return digest.hexdigest()[:10]


def ai_requestable(bill_by_root, ai_bills):
    """Bills without an AI summary that readers may ask for (the button in templates/_ai.html,
    server/ai-request.php, tools/discord/bot.py): every bill page's root and every print's root
    print, with enough print text to summarise, less those blocked by hand (data/ai/blocked.json)."""
    blocked_path = DATA / "ai" / "blocked.json"
    blocked = set(json.loads(blocked_path.read_text(encoding="utf-8"))) if blocked_path.exists() else set()
    roots = set(bill_by_root)
    for path in (DATA / "prints").glob("*.json"):
        meta = print_meta(path.stem)
        if isinstance(meta, dict) and meta.get("processPrint"):
            roots.add(str(meta["processPrint"][0]))
    return {r for r in roots if r.isdigit() and r not in ai_bills and r not in blocked
            and len(print_text(r) or "") >= AI_MIN_TEXT}


DISCORD_INVITE = "https://discord.gg/nxQ8TcqKVQ"   # tools/discord: #zasady, no expiry, no use limit
AI_MIN_TEXT = 1500   # characters of print text below which a print is a cover letter, not a bill


@cache
def static_version(name):
    """Content version of one script in static/ that only some pages load
    ("static/breakdown.js?v=<this>"), so that changing it does not change
    every page as a new asset_version() would."""
    return hashlib.sha256((STATIC / name).read_bytes()).hexdigest()[:10]


def _env(lang):
    env = Environment(
        loader=FileSystemLoader(TEMPLATES),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True, lstrip_blocks=True,
    )
    t = translator(lang)
    env.filters["date_pl"] = date_fmt(lang)
    env.filters["lower_first"] = lambda s: s[:1].lower() + s[1:] if s else s   # "Zmarł" mid-sentence
    env.filters["pct"] = pct_fmt(lang)
    env.filters["date_range"] = date_range_fmt(lang)
    env.filters["plural"] = plural_fmt(lang)
    # 45171 -> "45 171" (a non-breaking space, as Polish writes it), "45,171" in English
    env.filters["num"] = lambda n: f"{n:,}".replace(",", "\u00a0" if lang == "pl" else ",")
    env.filters["groupby_consecutive"] = groupby_consecutive
    env.filters["agenda_json"] = agenda_json
    env.filters["tag_slug"] = tag_slug
    env.filters["pl_sort"] = polish_sort   # Polish alphabetical order (Jinja's sort puts Ł after Z)
    # Proposer labels are data, except these two.
    env.filters["roman"] = roman
    # "szósta kadencja" / "6th term"
    env.filters["ordinal"] = (lambda n: ORDINALS[n - 1] if n <= len(ORDINALS) else f"{n}.") if lang == "pl" else \
        (lambda n: ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"][n - 1] if n <= 10 else f"{n}th")
    env.filters["cap"] = lambda s: s[:1].upper() + s[1:] if s else s   # "minister zdrowia" -> "Minister zdrowia"
    env.filters["who"] = lambda name: t(name) if name in ("Senat", "(nieustalony)") else club_label(name)
    env.filters["club_label"] = club_label   # "RozwojPlus" -> "Rozwój Plus", for text, not addresses
    env.globals.update(
        _=t, N_=N_, script_t=script_catalog(lang) if lang != "pl" else {}, lang=lang, SITE_URL=SITE_URL, asset_version=asset_version(),
        sitting_name=sitting_name(lang), term_name=f"{TERM}. kadencja" if lang == "pl" else f"{TERM}th term",
        anchor=anchor, club_slug=club_slug, club_logo_url=lambda c, root: _static_url(club_logo_src(c), root, lang), club_logo_class=club_logo_class, source_items=source_items, print_paragraphs=print_paragraphs, print_too_big=print_too_big, consultation_url=consultation_url,
        field_names=lambda tr: {n: tr(n) for n in professions.ORDER},
        education_names=lambda tr: {n: tr(n) for n in professions.EDUCATION},
        degree_names=lambda tr: {n: tr(n) for n in schools.DEGREES + [schools.NONE]},
        study_names=lambda tr: {n: tr(n) for n, _ in schools.FIELDS + [(schools.OTHER, None)]},
        VOTE_LABEL=VOTE_LABEL, LINE_LABEL=LINE_LABEL, MAJORITY_LABEL=MAJORITY_LABEL, KIND_LABEL=KIND_LABEL,
        print_url=print_url, pdf_url=pdf_url, act_url=act_url, TERM=TERM,
        post_weight=social.weight, POST_LIMIT=social.LIMIT, CARD_DIR=social.CARD_DIR,
        static_version=static_version, vote_url=vote_url, club_short=club_short, transcript_url=committees.transcript_url,
        QUESTIONS_SHOWN=QUESTIONS_SHOWN, GA_ID=GA_ID, POLISH_ORDINALS=ORDINALS,
        geo=geo.load(), district_powiats=geo.powiats_of,   # the constituency maps (templates/_map.html)
    )
    return env, t


def _static_url(path, root, lang):
    """A file under static/ as a page links it, from the page's root (on an English page "../en/": static/ is not
    under en/), or None for no file."""
    if not path:
        return None
    if lang != "pl" and root.endswith(f"{lang}/"):
        root = root[: -len(lang) - 1]
    return f"{root}static/{path}"


def _pages(ctx):
    """(template, path, extra context) for every page of one language."""
    yield "index.html", "index.html", {}
    yield "sittings.html", "posiedzenia.html", {}
    yield "bills.html", "ustawy.html", {}
    yield "mps.html", "poslowie.html", {"places": places.by_district(), "population": places.population()}
    yield "clubs.html", "kluby.html", {}
    yield "districts.html", "okregi.html", {"map_layers": geo.layers(ctx["districts"])}
    for d in ctx["districts"]:
        yield "district.html", f"okreg/{d['num']}.html", {"d": d}
    yield "amendments.html", "poprawki.html", {}
    yield "pending.html", "poprawki-oczekujace.html", {}
    yield "frozen.html", "zamrazarka.html", {}
    yield "vetoes.html", "weta.html", {}
    yield "predict.html", "przewiduj.html", {}   # predict how the Sejm will vote on a bill (static/predict.js)
    yield "absences.html", "gdyby-wszyscy-byli.html", {}   # votes the MPs who did not vote would have turned
    yield "ai.html", "ai/index.html", {}
    for x in ctx["vetoes"]["vetoes"]:
        yield "veto.html", f"weto/{x['slug']}.html", {"x": x}
    yield "live_vote.html", "glosowanie-na-zywo.html", {}
    yield "compare.html", "porownaj-glosowania.html", {}
    yield "stats.html", "statystyki.html", {}
    yield "tags.html", "tematy.html", {}
    for t in ctx["tag_index"]:
        yield "tag.html", f"temat/{t['slug']}.html", {"t": t}
    yield "adopted.html", "skuteczne-poprawki.html", {}
    yield "method.html", "metodologia.html", {}
    yield "search.html", "szukaj.html", {}
    yield "api.html", "api.html", {}
    yield "privacy.html", "prywatnosc.html", {}
    yield "summaries.html", "podsumowania.html", {}
    yield "upcoming.html", "nadchodzace-posiedzenie.html", {}
    yield "timetable.html", "harmonogram-obrad.html", {}
    yield "tierlist.html", "tierlista.html", {}
    yield "compass.html", "kompas.html", {}
    yield "latest.html", "ostatnie-posiedzenie.html", {}
    yield "events.html", "wydarzenia.html", {}
    yield "mps_for_you.html", "poslowie-dla-ciebie.html", {}
    yield "league.html", "liga.html", {}
    yield "schedule.html", "transmisje.html", {}
    yield "questions.html", "interpelacje.html", {}
    yield "committees.html", "komisje.html", {}
    yield "committee_changes.html", "komisje-zmiany.html", {}
    for c in ctx["committee_rows"]:
        yield "committee.html", f"komisja/{c['code']}.html", {"c": c}
    for c in ctx["club_rows"]:
        yield "club.html", f"klub/{c['slug']}.html", {"c": c}
    for name, votes in ctx["by_proposer"].items():
        yield "proposer.html", f"poprawki/{club_slug(name)}.html", {"name": name, "votes": votes}
    for s, votings in ctx["sittings"].items():
        yield "sitting.html", f"posiedzenie/{s}.html", {
            "sitting": s, "votings": votings, "sitting_clubs": {club for v in votings for club in v["ballots"]},
            "agenda": ctx["sitting_agendas"].get(s)}
        for v in votings:
            # MPs in the hall who did not vote (sejmomat/absences.py): the page lists them apart from the absent
            got = ctx["absences"]["classes"].get((v["sitting"], v["votingNumber"]), {})
            yield "voting.html", f"glosowanie/{s}-{v['votingNumber']}.html", {
                "v": v, "in_hall": {mp for mp, kind in got.items() if kind == "hall"},
                "left_hall": {mp for mp, kind in got.items() if kind == "left"}}
    for b in ctx["bills"]:
        yield "bill.html", f"ustawa/{b['root']}.html", {"b": b}
    for r in ctx["mp_rows"]:
        yield "mp.html", f"posel/{r['mp']['id']}.html", {"r": r}
    for num in ctx["printed_list"]:
        meta = print_meta(num)
        title = (meta or {}).get("title") or ""
        # a bill's print: what it would change in the acts in force (a bill before its first
        # reading has no bill page yet, so this is where it is shown)
        law = bill_changes(print_text(num)) if "projekt ustawy" in title.lower() and "prawozdanie" not in title else []
        bill = "projekt ustawy" in title.lower() and "prawozdanie" not in title
        yield "print.html", f"druk/{num}.html", {"num": num, "meta": meta, "law": law,
                                                 "osr": osr.read(print_text(num)) if bill else None,
                                                 "sejm_consult": ctx["sejm_consults"].get(num)}


def profession_table(mp_rows):
    """MPs in office by their profession's field (sejmomat/professions.py) and club: {"clubs": [club
    ids, largest first], "rows": [{"field", "total", "by_club": {club: n}}], largest first with "Inne"
    and "Brak danych" last, "top": [(profession as stated, n)], the most common ten}."""
    active = [r["mp"] for r in mp_rows if r["mp"].get("active", True)]
    size = Counter(m.get("club") or "" for m in active)
    clubs = sorted(size, key=lambda c: (c == "", -size[c], c))   # largest first, the independents last
    rows = defaultdict(Counter)
    for m in active:
        rows[professions.field(m.get("profession"))][m.get("club") or ""] += 1
    tail = {professions.OTHER, professions.UNKNOWN}
    out = sorted(({"field": f, "total": sum(c.values()), "by_club": dict(c)} for f, c in rows.items()),
                 key=lambda r: (r["field"] in tail, -r["total"], r["field"]))
    top = Counter((m.get("profession") or "").strip().lower() for m in active if (m.get("profession") or "").strip())
    edu = defaultdict(Counter)
    for m in active:
        k = professions.education(m.get("educationLevel"))
        edu[professions.EDUCATION[k] if k < len(professions.EDUCATION) else professions.UNKNOWN][m.get("club") or ""] += 1
    order = professions.EDUCATION + [professions.UNKNOWN]
    education = [{"level": lv, "total": sum(edu[lv].values()), "by_club": dict(edu[lv])} for lv in order if lv in edu]
    # age: groups by club, and each club's median, youngest and oldest
    today = date.today()
    ages = [(m.get("club") or "", professions.age(m.get("birthDate"), today)) for m in active]
    ages = [(c, a) for c, a in ages if a is not None]
    groups = defaultdict(Counter)
    for c, a in ages:
        groups[professions.age_group(a)][c] += 1
    age_rows = [{"group": label, "total": sum(groups[label].values()), "by_club": dict(groups[label])}
                for _, label in professions.AGE_GROUPS if label in groups]

    def summary(xs):
        xs = sorted(xs)
        return {"median": xs[len(xs) // 2] if len(xs) % 2 else (xs[len(xs) // 2 - 1] + xs[len(xs) // 2]) / 2,
                "mean": round(sum(xs) / len(xs), 1), "min": xs[0], "max": xs[-1], "n": len(xs)} if xs else None
    by_club_age = {c: summary([a for cc, a in ages if cc == c]) for c in clubs}
    # degree and field of study, where the MP's "Ukończona szkoła" is known (sejmomat/schools.py)
    known = schools.load()
    deg, stud = defaultdict(Counter), defaultdict(Counter)
    for m in active:
        text = known.get(str(m["id"]))
        if text is None:
            continue
        deg[schools.degree(text)][m.get("club") or ""] += 1
        f = schools.field(text)
        if f:
            stud[f][m.get("club") or ""] += 1
    enough = sum(1 for m in active if str(m["id"]) in known) >= 0.9 * len(active)   # a few would mislead
    degrees = [{"level": d, "total": sum(deg[d].values()), "by_club": dict(deg[d])}
               for d in schools.DEGREES + [schools.NONE] if d in deg] if enough else []
    studies = sorted(({"level": f, "total": sum(c.values()), "by_club": dict(c)} for f, c in stud.items()),
                     key=lambda r: (r["level"] == schools.OTHER, -r["total"])) if enough else []
    return {"clubs": clubs, "rows": out, "education": education, "ages": age_rows, "age_by_club": by_club_age,
            "degrees": degrees, "studies": studies, "schools_known": sum(1 for m in active if str(m["id"]) in known),
            "age_all": summary([a for _, a in ages]),
            "top": sorted(top.items(), key=lambda kv: (-kv[1], kv[0]))[:10], "count": len(active)}


def load_consultations():
    """The Sejm's public consultations by print (data/consultations.json, fetch.fetch_consultations)."""
    path = DATA / "consultations.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def consultation_url(number):
    """The PDF of a consultation's results (the survey's answers), by the bill's number at the Sejm
    ("RPW/34574/2026" -> RPW-34574-2026_wyniki.pdf)."""
    name = quote(number.replace("/", "-")) + "_wyniki"
    return f"https://orka.sejm.gov.pl/Konsultacje{TERM}.nsf/nazwa/{name}/$file/{name}.pdf"


def _lang_path(lang, path):
    return path if lang == "pl" else f"{lang}/{path}"


def _write_sitemap(paths):
    if not SITE_URL:
        return
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for path in paths:
        alts = "".join(
            f'<xhtml:link rel="alternate" hreflang="{l}" href="{SITE_URL}{_lang_path(l, path)}"/>' for l in LANGS
        )
        for lang in LANGS:
            out.append(f"<url><loc>{SITE_URL}{_lang_path(lang, path)}</loc>{alts}</url>")
    out.append("</urlset>")
    (SITE / "sitemap.xml").write_text("\n".join(out), encoding="utf-8")


def _write_json(path, data, **dumps):
    """A data file for the browser or the API: compact and in UTF-8 unless told otherwise (indent=…,
    separators=None for the default ", " and ": "); its folder made if need be."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, **{"ensure_ascii": False, "separators": (",", ":"), **dumps}), encoding="utf-8")


def _write_data_files(ctx):
    """The JSON files the site's scripts load (dane/) and the API files written outside api_out."""
    # Fun facts for the stream's quiet moments (tools/livestream.py).
    _write_json(SITE / "api" / "v1" / "ciekawostki.json", facts(ctx), indent=1, separators=None)
    # Bills a reader may ask an AI summary for (server/ai-request.php accepts only these).
    _write_json(SITE / "api" / "v1" / "ai-eligible.json", sorted(ctx["ai_eligible"], key=int), separators=None)
    # The maps on the stats page (static/stats.js).
    _write_json(SITE / "dane" / "statystyki.json", ctx["voting_stats"]["json"])
    # Named votes, loaded by voting pages on demand: one file per sitting.
    for s, votings in ctx["sittings"].items():
        _write_json(SITE / "dane" / "glosy" / f"{s}.json", {v["votingNumber"]: v["ballots"] for v in votings})
    # Uzupełnij słowo: one file a day, read by the game for the day being played.
    for day, rounds in ctx["fill_gaps"].items():
        _write_json(SITE / "api" / "v1" / "slowa" / f"{day}.json", rounds)
    # An MP's interpellations and written questions when there are more than
    # the page shows, loaded when asked for (static/questions.js).
    for r in ctx["mp_rows"]:
        if len(r["questions"]) > QUESTIONS_SHOWN:
            _write_json(SITE / "dane" / "pytania" / f"{r['mp']['id']}.json",
                        [{"d": i["date"], "k": i["kind"], "n": i["num"], "t": i["title"], "to": i["to"], "a": i["answered"],
                          "days": i["days"], "l": i["late"], "o": i["overdue"], "p": i["prolonged"], "w": i["web"]}
                         for i in r["questions"]])
    # What was voted on at a sitting, its outcome (in both languages) and every
    # club's line: read, with the ballots above, by the votes-by-sitting
    # tables on MP and club pages (static/breakdown.js).
    en = translator("en")
    for s, votings in ctx["sittings"].items():
        _write_json(SITE / "dane" / "posiedzenia" / f"{s}.json", [
            {"n": v["votingNumber"], "t": v.get("topic") or "", "a": v["agenda"], "o": v["outcome_class"],
             "l": [v["outcome"], en(v["outcome"])], "c": {club: c["line"] for club, c in v["clubs"].items()}}
            for v in votings])
    # Each MP's speeches with their texts, for the "Wystąpienia" list (static/speeches.js).
    for mp, items in ctx["speeches_by_mp"].items():
        for name, part in zip((f"{mp}.json", f"{mp}.tekst.json"), speeches.split_for_site(items)):
            _write_json(SITE / "dane" / "wystapienia" / name, part)
    # Each bill's debate, with the texts (a debate is a few dozen speeches at most).
    for root, items in ctx["speeches_by_bill"].items():
        _write_json(SITE / "dane" / "debaty" / f"{root}.json", items)
    _write_json(SITE / "dane" / "poslowie.json", {m["id"]: m["firstLastName"] for m in ctx["mps"].values()})

    # The MP tier list (tierlista.html, static/tierlist.js): the sitting MPs with what its filters use.
    # Ages are worked out in the browser from the birth date; terms are those served since 1997 and this one.
    tier_mps = [{"i": r["mp"]["id"], "n": r["mp"]["firstLastName"], "s": r["mp"].get("lastName") or r["mp"]["firstLastName"].split()[-1],
                 "c": r["mp"].get("club") or "niez.", "d": r["mp"].get("districtNum"), "dn": r["mp"].get("districtName") or "",
                 "w": r["mp"].get("voivodeship") or "", "b": (r["mp"].get("birthDate") or "")[:10], "t": len(r.get("terms") or [TERM])}
                for r in ctx["mp_rows"] if r["mp"].get("active")]
    tier_clubs = sorted({m["c"] for m in tier_mps}, key=lambda c: (c == "niez.", -sum(m["c"] == c for m in tier_mps), c))
    _write_json(SITE / "dane" / "tierlista.json",
                {"term": TERM, "mps": sorted(tier_mps, key=lambda m: (polish_key(m["s"]), polish_key(m["n"]))),
                 "clubs": [[c, "Niezrzeszeni" if c == "niez." else club_short(c)] for c in tier_clubs]})

    # Kompas sejmowy (kompas.html, static/kompas.js, sejmomat/kompas.py): questions, clubs' and MPs' positions.
    from . import kompas
    district_names = {r["mp"]["districtNum"]: r["mp"].get("districtName") or "" for r in ctx["mp_rows"] if r["mp"].get("districtNum")}
    compass = kompas.build(ctx, places.by_district(), district_names, places.population())
    if compass:
        for name, doc in zip(("kompas.json", "kompas-bezrobotni.json"), compass):
            doc["term"] = TERM   # for the MP photo on the image to share
            _write_json(SITE / "dane" / name, doc)

    # Interests on the home page: recent events and suggested MPs per topic (sejmomat/interests.py, static/home.js).
    committee_list = json.loads((DATA / "committees.json").read_text(encoding="utf-8")) if (DATA / "committees.json").exists() else []
    _write_json(SITE / "dane" / "zainteresowania.json",
                interests.build(ctx, processes.load(), committee_list, today=ctx["generated"].date(), en=translator("en")))

    sala = interests.hall(ctx, committee_list, today=ctx["generated"].date())
    if sala:
        _write_json(SITE / "dane" / "sala.json", sala)



def _write_htaccess():
    """The hosting's settings: Apache/LiteSpeed .htaccess files for the site, the API and each language."""
    # Apache/LiteSpeed hosting (e.g. Hostinger): let other sites use the API,
    # serve JSON with the right type, compress text.
    (SITE / "api" / ".htaccess").write_text(
        '<IfModule mod_headers.c>\n  Header set Access-Control-Allow-Origin "*"\n</IfModule>\n'
        "AddType application/json .json\n")
    for lang in LANGS[1:]:   # an English address that does not exist gets the English page
        (SITE / lang / ".htaccess").write_text(f"ErrorDocument 404 /{lang}/404.html\n")
    (SITE / ".htaccess").write_text(htaccess())



def htaccess():
    """The site's .htaccess: short addresses (sejmomat.pl/kompas, /3242), one host, caching. tests/test_links.py
    checks the short addresses printed on cards and said on the stream."""
    return (
        "AddDefaultCharset UTF-8\n"
        "ErrorDocument 404 /404.html\n"
        # short links to a print, said on the stream: sejmomat.pl/3242 -> druk/3242.html, also
        # an additional report, sejmomat.pl/3242-A (a #poprawka-5 after it is kept by the browser
        # through the redirect)
        "<IfModule mod_rewrite.c>\n  RewriteEngine On\n"
        # one address: www.sejmomat.pl -> sejmomat.pl, path and query kept (the browser keeps a #k=…).
        # The league's login cookie belongs to one host only, so on www a signed-in reader looked signed out.
        "  RewriteCond %{HTTP_HOST} ^www\\.(.+)$ [NC]\n"
        "  RewriteRule ^ https://%1%{REQUEST_URI} [R=301,L]\n"
        "  RewriteRule ^([0-9]{1,5}(-[A-Z])?)/?$ /druk/$1.html [R=302,L]\n"
        # the fantasy game's address said on the stream: sejmomat.pl/fantasy -> liga.html
        "  RewriteRule ^fantasy/?$ /liga.html [R=302,L]\n"
        # predictions and Co gdyby?, as printed on the post cards: sejmomat.pl/przewiduj, sejmomat.pl/co-gdyby
        "  RewriteRule ^przewiduj/?$ /przewiduj.html [R=302,L]\n"
        "  RewriteRule ^co-gdyby/?$ /gdyby-wszyscy-byli.html [R=302,L]\n"
        # the compass, as on its image to share; a result's #k=… is kept by the browser through the redirect
        "  RewriteRule ^kompas/?$ /kompas.html [R=302,L]\n"
        # the Discord server's permanent invite (made by the bot, never expires): sejmomat.pl/discord
        f"  RewriteRule ^discord/?$ {DISCORD_INVITE} [R=302,L]\n</IfModule>\n"
        "<IfModule mod_deflate.c>\n"
        "  AddOutputFilterByType DEFLATE text/html text/css application/javascript application/json application/xml\n"
        "</IfModule>\n"
        # Scripts and styles change with deploys and carry site-wide features
        # (they are not versioned in the page URLs), so browsers and the
        # host's CDN may keep them only briefly. The host's default is 7 days.
        "<IfModule mod_expires.c>\n  ExpiresActive On\n"
        + "".join(f'  ExpiresByType {t} "access plus 10 minutes"\n' for t in (
            "text/css", "application/javascript", "application/x-javascript", "text/javascript"))
        + "</IfModule>\n"
        # Pages are checked with the server on every visit (an unchanged page
        # costs a short "not modified" answer). Without this, browsers guess
        # how long to keep a page and can show an old one after a deploy.
        '<IfModule mod_headers.c>\n  <FilesMatch "\\.html$">\n'
        '    Header set Cache-Control "no-cache"\n  </FilesMatch>\n</IfModule>\n'
    )


def run():
    ctx = build_context()
    if SITE.exists():
        shutil.rmtree(SITE)
    shutil.copytree(STATIC, SITE / "static")
    shutil.copy(STATIC / "favicon.ico", SITE / "favicon.ico")  # where browsers and feed readers look first
    # the speedrun's leaderboard: the one piece of the site that runs on the server (PHP)
    shutil.copytree(ROOT / "server", SITE / "srv")
    # Sejmdle: self-contained games that read the JSON API (test bench here;
    # the folder can be served from another host by changing its API address).
    shutil.copytree(ROOT / "games" / "sejmdle", SITE / "sejmdle")

    # Day summaries as images. They need Pillow and a font; without either
    # the summaries are still published, as text only.
    try:
        from .card import write_bill_cards, write_cards
        write_cards(ctx["summaries"], SITE)
        write_bill_cards(ctx["summaries"], SITE)   # a post's images for each law decided (social.bill_posts)
    except (ImportError, RuntimeError) as e:
        print(f"summary images skipped: {e}")
    try:
        from .card import write_club_cards
        write_club_cards(ctx["club_rows"], ctx["by_proposer"], ctx["sittings"], SITE)
    except (ImportError, RuntimeError) as e:
        print(f"club images skipped: {e}")

    pages = list(_pages(ctx))
    for lang in LANGS:
        env, t = _env(lang)
        env.globals["club_pages"] = {c["id"] for c in ctx["club_rows"]}   # clubs with a page (club_link in _macros.html)
        env.globals["tag_pages"] = {t["slug"] for t in ctx["tag_index"]}   # topics with a page (tag_chips: only voted ones)
        for template, path, extra in pages:
            full = _lang_path(lang, path)
            site_root = "../" * full.count("/")
            out = SITE / full
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(env.get_template(template).render(
                root=site_root + ("" if lang == "pl" else f"{lang}/"),
                site_root=site_root, path=path, full_path=full,
                alternates={l: site_root + _lang_path(l, path) for l in LANGS},
                **ctx, **extra,
            ), encoding="utf-8")
        # the page for an address that does not exist (.htaccess below): served at any address,
        # so its links start from the domain's root
        (SITE / _lang_path(lang, "404.html")).write_text(env.get_template("not_found.html").render(
            root="/" + ("" if lang == "pl" else f"{lang}/"), site_root="/", path="404.html", full_path=_lang_path(lang, "404.html"),
            alternates={l: "/" + ("" if l == "pl" else f"{l}/") for l in LANGS}, **ctx), encoding="utf-8")
        if getattr(t, "missing", None):
            print(f"[{lang}] untranslated strings: {sorted(t.missing)}")

    # Sejmdle: the catalog and a page per game, under the site's header (sejmomat/sejmdle.py,
    # which the quick publish runs too)
    sejmdle.write(SITE / "sejmdle")

    _write_data_files(ctx)
    write_api({**ctx, "print_meta": print_meta, "source_items": source_items}, ctx["generated"])
    # Sejmowa liga: the kolejka, prices and points the game's server reads (server/fantasy.php)
    from . import fantasy
    fantasy.write(ctx, SITE)

    _write_htaccess()
    _write_sitemap([p for _, p, _ in pages])
    robots = "User-agent: *\nAllow: /\n"
    if SITE_URL:
        robots += f"Sitemap: {SITE_URL}sitemap.xml\n"
    (SITE / "robots.txt").write_text(robots)

    linked, total = ctx["coverage"]
    print(f"site built: {sum(len(v) for v in ctx['sittings'].values())} votings, "
          f"{len(ctx['bills'])} bills, {len(ctx['mp_rows'])} MPs, "
          f"{len(ctx['printed_list'])} prints, amendments linked {linked}/{total}")
    (SITE / "coverage.json").write_text(json.dumps({"linked": linked, "total": total}))
