"""Sejmplayer (sejmplayer/<sitting>-<date>.html, static/sejmplayer.js): a sitting day's recorded debates on the whole
screen, with the transcript of every statement following the recording, who is speaking and what the debate is about.
Chosen in the series ux/wybory/sejmomat-sejmplayer-ux.json (three columns, dark).

A page per sitting day with recorded debates: its agenda items that were debated that day, each with the span of the
day's video it takes, the statements in it and their part of the debate (the rapporteur, the clubs' round, the
discussion, the government and guests), the vote that settled it at that sitting and how each speaker voted in it.
The statements' texts and times come from the day's captions file (dane/napisy/<sitting>-<date>.json), which the
browser already loads for the recordings on the sitting's page.
"""
from datetime import datetime

from . import votes as vote_rules
from .clubs import colour_key
from .speeches import _when

CLUB_MIN = 75   # seconds: a shorter MP's speech ends the clubs' round (tools/clips.py club_round)
# the votes that settle an item, in order of preference: the vote on the whole, then the other motions deciding a bill
SETTLING = ("final", "reject_senate", "veto", "reject_bill", "no_confidence", "confidence", "reject_info")


def _seconds(x):
    return (datetime.fromisoformat(x["end"]) - datetime.fromisoformat(x["start"])).total_seconds()


def _mp_speech(x):
    """An MP speaking as an MP (not as a minister or another office)."""
    f = (x.get("function") or "").lower()
    return bool(x.get("mp")) and "poseł" in f and not any(w in f for w in ("minister", "stanu", "prezes"))


def roles(speakers):
    """{statement number: part of the debate} for an item's spoken statements of one day, in the order given:
    "rap" the rapporteur, "club" the clubs' round (after the opening, one MP's speech per club of CLUB_MIN seconds or
    more, two MPs of a club in a row sharing its time; at least three clubs, else there is no round), "debate" the
    other MPs (questions, the discussion), "guest" the government and other guests."""
    out = {}
    i = 0
    while i < len(speakers) and (speakers[i].get("rapporteur") or not _mp_speech(speakers[i])):
        i += 1
    i = max(i, 1) if speakers else 0
    round_, seen, last = [], set(), None
    for x in speakers[i:]:
        if not _mp_speech(x) or x.get("rapporteur"):
            break
        key = x.get("club") or f"mp:{x['mp']}"
        if key == last:
            round_.append(x["num"])
            continue
        if key in seen or _seconds(x) < CLUB_MIN:
            break
        seen.add(key)
        last = key
        round_.append(x["num"])
    if len(seen) < 3:
        round_ = []
    for x in speakers:
        out[x["num"]] = ("rap" if x.get("rapporteur") else "club" if x["num"] in round_
                         else "debate" if _mp_speech(x) else "guest")
    return out


def settling(votes):
    """The vote that settled an item at the sitting: the latest of the most decisive kind (SETTLING), else the item's
    last vote; None without votes."""
    kinds = {}
    for v in votes:
        m = vote_rules.motion(v)
        if m and m[0] in SETTLING:
            kinds[m[0]] = v
    return next((kinds[k] for k in SETTLING if k in kinds), votes[-1] if votes else None)


def _span(clip):
    q = dict(part.split("=", 1) for part in clip.split("?", 1)[1].split("&"))
    return int(q["start"]) // 1000, int(q["stop"]) // 1000


def segments(spoken, start, stop):
    """The statements of an item as parts of its recording, for the bar drawn on the sitting page's way into the
    player: [left %, width %, the speaker's club's colour key ("other" for the government and guests)]."""
    total = max(stop - start, 1)
    out = []
    for x in spoken:
        a = max(_when(x["start"]).timestamp() - start, 0)
        b = min(_when(x["end"]).timestamp() - start, total)
        if b <= a:
            continue
        out.append([round(a / total * 100, 2), round(max((b - a) / total * 100 - .3, .4), 2),
                    colour_key(x["club"]) if x.get("mp") and x.get("club") else "other"])
    return out


def days(sitting_agendas, captions, mp_rows):
    """{"<sitting>-<date>": {"sitting", "date", "items": [...], "data": {...}}} for every sitting day with a recorded
    debate and captions. An item is the agenda's (kind, rest, prints, bill...) with "vote" (settling(), or None);
    "segments" {item: its statements as parts of the recording} (segments(); a joint debate's under each of its
    items); "data" is what static/sejmplayer.js reads: per item its number, the video's address, the statements in it, their
    parts, how the speakers voted in the item's vote and how many of their club voted the same; per MP the figures
    the speaker panel shows."""
    by_id = {r["mp"]["id"]: r for r in mp_rows}
    out = {}
    for s, a in sorted(sitting_agendas.items()):
        for g in a["groups"]:
            for item in g["items"]:
                for day, clip in item.get("clips") or []:
                    key = f"{s}-{day}"
                    if key not in captions:
                        continue
                    spoken = [x for x in item["speakers"] if x["date"] == day and not x["unspoken"] and x["start"] and x["end"]]
                    if not spoken:
                        continue
                    page = out.setdefault(key, {"sitting": s, "date": day, "items": [], "segments": {}, "data": {"items": [], "mps": {}}})
                    # a joint debate ("6. i 7.") lists its speeches under each of its items: shown once, under the
                    # first, which the others' numbers lead to
                    shared = next((it for it in page["data"]["items"] if set(it["nums"]) & {x["num"] for x in spoken}), None)
                    if shared:
                        shared["also"] = shared.get("also", []) + [item["n"]]
                        page["segments"][item["n"]] = page["segments"][shared["n"]]
                        continue
                    vote = settling(item.get("votes") or [])
                    ballot = {}
                    if vote:
                        for club, codes in vote["ballots"].items():
                            for code, ids in codes.items():
                                for mp in ids:
                                    ballot[mp] = (club, code)
                    voted, same = {}, {}
                    for x in spoken:
                        if x["mp"] in ballot:
                            club, code = ballot[x["mp"]]
                            voted[x["mp"]] = code
                            same[x["mp"]] = [len(vote["ballots"][club].get(code, [])), sum(len(i) for i in vote["ballots"][club].values())]
                        r = by_id.get(x["mp"])
                        if r and str(x["mp"]) not in page["data"]["mps"]:
                            page["data"]["mps"][str(x["mp"])] = {
                                "d": r["mp"].get("districtNum"), "dn": r["mp"].get("districtName"),
                                "sp": (r.get("speeches") or {}).get("spoken") or 0, "mv": r.get("switches") or 0}
                    base = clip.split("?", 1)[0]
                    start, stop = _span(clip)
                    page["items"].append({**item, "vote": vote, "day_speakers": spoken})
                    page["segments"][item["n"]] = segments(spoken, start, stop)
                    page["data"]["items"].append({
                        "n": item["n"], "video": base, "from": start, "to": stop, "nums": [x["num"] for x in spoken],
                        "roles": {str(k): v for k, v in roles(spoken).items()},
                        "vote": {str(k): v for k, v in voted.items()}, "same": {str(k): v for k, v in same.items()}})
    for key, page in out.items():
        page["data"]["key"] = key
    return out


def by_bill(player_days):
    """{bill's root print: [(page key, agenda item, date)]}: the debates on a bill that a Sejmplayer page shows, in
    date order (the bill page's link to them)."""
    out = {}
    for key, page in sorted(player_days.items(), key=lambda kv: kv[1]["date"]):
        for item in page["items"]:
            if item.get("bill"):
                out.setdefault(item["bill"], []).append((key, item["n"], page["date"]))
    return out


def link(sitting, date, point=None, num=None):
    """A Sejmplayer page's address from the site's root: the day, then the item or the statement to start at."""
    q = f"?p={point}" if point else f"?n={num}" if num else ""
    return f"sejmplayer/{sitting}-{date}.html{q}"

