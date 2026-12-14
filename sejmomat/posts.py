"""Graphics and captions to post by hand, one folder per day.

    python -m sejmomat.posts                 # today's posts
    python -m sejmomat.posts 2026-10-21      # a given day
    python -m sejmomat.posts --days 7        # today and the six days after
    python -m sejmomat.posts post [--dry-run]   # post the A-to-Z MPs due now (.github/workflows/social-adoz.yml)
    python -m sejmomat.posts post 2026-12-08 --dry-run   # what that day's late run would post

Each day gets posts/<date>/: the images, and posts.txt with a caption and
an image description (alt text) for each. The folder is not in git and not
on the site. What a day holds:

- "MPs from A to Z" (#SejmOdADoZ, also on the images): every MP serving when the series started, by surname,
  posted on X by the `post` command from SERIES_START, one or two a day, spread
  evenly so the last goes out on SERIES_END (before the earliest possible
  election day). Each day's number keeps the series on that even line (due_today()), so a
  missed run is made up over the days after. The order is fixed in
  data/posts_order.json, so it never shifts; an MP who has left the Sejm by
  their day is skipped, and MPs who join later are added at the end.
- once a week a club (the current ones, largest first, in turn) and once a
  week a minister (those asked most, in turn): how they answer MPs'
  questions.
- the morning after a voting day, that day's summary (as on podsumowania.html).

Every figure comes straight from the data, drawn on the day it is made.
Captions carry no links (the services show posts with links to fewer
people); the images name sejmomat.pl in their footer.
Run it after `git pull`, so data/ has the latest votes.
"""
import io
import json
import os
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

from .config import CACHE, DATA, ROOT, TERM

START = date(2026, 10, 18)   # the first day of the weekly club and minister posts
# MPs from A to Z on X: the first day, and the last. The election must fall on a Sunday from
# 13 October to 11 November 2027 (the President sets it); the earliest is 17 October, whose
# electoral silence begins on the 16th, so the series ends the day before.
SERIES_START = date(2026, 12, 8)
SERIES_END = date(2027, 10, 15)
LATE_RUN_HOUR = 15   # Warsaw time: a run before this posts one MP, a run after it the rest due that day
MAX_PER_DAY = 3      # the most a day takes when making up for missed runs
ORDER = DATA / "posts_order.json"
OUT = Path(__file__).resolve().parent.parent / "posts"
CLUB_DAY, MINISTER_DAY = 3, 6   # days of the series' week (0-6)
MIN_QUESTIONS = 100   # ministers with fewer questions are not featured
_ALPHABET = "aąbcćdeęfghijklłmnńoóprsśtuvwxyzźż"


def polish_key(text):
    """Sort key in Polish alphabetical order (ą after a, ł after l, …)."""
    return [(_ALPHABET.index(ch) if ch in _ALPHABET else 100 + ord(ch)) for ch in (text or "").lower()]


def order(mp_rows):
    """MP ids in the series' order, fixed in ORDER; new MPs go to the end."""
    ids = json.loads(ORDER.read_text(encoding="utf-8")) if ORDER.exists() else []
    if not ids:
        serving = [r["mp"] for r in mp_rows if r["mp"].get("active")]
        ids = [m["id"] for m in sorted(serving, key=lambda m: (polish_key(m.get("lastName")), polish_key(m["firstLastName"])))]
    known = set(ids)
    ids += [r["mp"]["id"] for r in mp_rows if r["mp"].get("active") and r["mp"]["id"] not in known]
    ORDER.write_text(json.dumps(ids) + "\n", encoding="utf-8")
    return ids


def due_today(done, left, day):
    """How many MPs go out on `day`, `done` having gone out before it and `left` still to go: what keeps
    the series on an even line from SERIES_START to SERIES_END (so days alternate between one and two and
    the last goes out on the last day), making up for missed runs at up to MAX_PER_DAY a day."""
    if day < SERIES_START or day > SERIES_END or left <= 0:
        return 0
    span = (SERIES_END - SERIES_START).days + 1
    target = round((done + left) * ((day - SERIES_START).days + 1) / span)
    return max(0, min(MAX_PER_DAY, left, target - done))


def schedule(done, queue, first, last):
    """{day: [MP ids]} from `first` to `last`, if every run goes out on time; `done` MPs posted
    before `first`, `queue` the ones still to post, in order."""
    out, queue = {}, list(queue)
    for k in range((last - first).days + 1):
        day = first + timedelta(days=k)
        n = due_today(done, len(queue), day)
        out[day], queue, done = queue[:n], queue[n:], done + n
    return out


def plan(day, clubs, ministers):
    """The weekly posts on `day`: (club or None, minister or None)."""
    i = (day - START).days
    if i < 0:
        return None, None
    club = clubs[(i // 7) % len(clubs)] if clubs and i % 7 == CLUB_DAY else None
    minister = ministers[(i // 7) % len(ministers)] if ministers and i % 7 == MINISTER_DAY else None
    return club, minister


def _state():
    from .social import STATE
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}


def queue(ids, rows, state):
    """MP ids still to post, in order: serving now and not posted yet (state["adoz"]: id -> day posted)."""
    done = state.get("adoz", {})
    return [i for i in ids if str(i) not in done and i in rows and rows[i]["mp"].get("active")]


def photo(mp_id):
    """An MP's photo: the site's copy (static/foto/oryginalne, tools/photos.py), else the Sejm's API's,
    kept in cache/photos/; None if unavailable."""
    from PIL import Image
    path = ROOT / "static" / "foto" / "oryginalne" / f"{mp_id}.jpg"
    if not path.exists():
        path = CACHE / "photos" / f"{mp_id}.jpg"
    if not path.exists():
        try:
            req = urllib.request.Request(f"https://api.sejm.gov.pl/sejm/term{TERM}/MP/{mp_id}/photo",
                                         headers={"User-Agent": "sejmomat"})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
        except Exception:
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    try:
        return Image.open(path)
    except Exception:
        return None


def _fit(lines, tail):
    """Caption from bullet lines and a closing line, dropping bullets until it fits a post."""
    from .social import LIMIT, weight
    while True:
        text = "\n".join(lines) + "\n\n" + tail
        if weight(text) <= LIMIT or len(lines) <= 1:
            return text
        lines = lines[:-1]


def mp_post(r, place, total):
    from .card import SERIES_TAG, pct, terms_label
    from .clubs import short as club_short
    mp, sp, q = r["mp"], r.get("speeches") or {}, r.get("q_stats") or {}
    who = ", ".join(x for x in (club_short(mp.get("club") or ""), mp.get("districtName") and f"okręg {mp['districtName']}") if x)
    speeches = (sp.get("spoken") or 0) + (sp.get("written") or 0)
    questions = q.get("int", 0) + q.get("zap", 0)
    standing = r.get("standing") or {}

    def top(measure):
        # where the MP stands among the sitting MPs (build.mp_standing)
        return f" (TOP {standing[measure]}%)" if measure in standing else ""

    lines = [f"🏛️ {mp['firstLastName']} ({who}), {terms_label(r['terms'])} w Sejmie. W tej kadencji:",
             f"🗳️ udział w głosowaniach: {pct(r['turnout'])}{top('turnout')}",
             f"↔️ wyłamania z linii klubu: {r['rebel_count']}",
             f"🎤 wystąpienia na sali: {speeches}{top('speeches')}",
             f"❓ interpelacje i zapytania: {questions}{top('questions')}"]
    caption = _fit(lines, f"{SERIES_TAG} {place}/{total}")
    alt = (f"Podsumowanie kadencji: {mp['firstLastName']}, {who}, {terms_label(r['terms'])} w Sejmie. Udział w głosowaniach {pct(r['turnout'])} "
           f"({r['cast']} z {r['eligible']}{'; TOP ' + str(standing['turnout']) + '%' if 'turnout' in standing else ''}), opuszczonych głosowań {r['eligible'] - r['cast']}, wyłamań z linii klubu "
           f"{r['rebel_count']}, wystąpień {speeches}{top('speeches')}, interpelacji i zapytań {questions}{top('questions')}. sejmomat.pl")
    return caption, alt


def club_post(c, label, proposed):
    from .card import pct
    sp = c.get("speeches") or {}
    adopted = sum(1 for v in proposed if v["outcome_class"] == "adopted")
    lines = [f"🏛️ {label} w {TERM}. kadencji Sejmu:",
             f"🤝 spójność w głosowaniach: {pct(c['cohesion'])}",
             f"🏆 skuteczność (wygrane głosowania): {pct(c['effectiveness'])}",
             f"🎤 wystąpienia na sali: {(sp.get('spoken') or 0) + (sp.get('written') or 0)}",
             f"✏️ poprawki i wnioski, które przeszły: {adopted} z {len(proposed)}"]
    caption = _fit(lines, "#Sejm")
    alt = (f"Podsumowanie kadencji klubu {label}: spójność {pct(c['cohesion'])}, skuteczność {pct(c['effectiveness'])}, "
           f"z {len(proposed)} zgłoszonych poprawek i wniosków przeszło {adopted}, oraz kluby, z którymi głosuje najczęściej. sejmomat.pl")
    return caption, alt


def minister_post(t, deadline):
    from .card import pct
    name = t["name"]
    lines = [f"📨 Jak {name} odpowiada na pytania posłów ({TERM}. kadencja):",
             f"✅ pytania: {t['received']}, z odpowiedzią: {pct(t['answered'] / (t['received'] or 1))}",
             f"⏱️ typowy czas odpowiedzi: {t['median']} dni (termin: {deadline})" if t["median"] is not None else "",
             f"⚠️ odpowiedzi po terminie: {t['late']}",
             f"🚫 bez odpowiedzi po terminie: {t['overdue']}"]
    caption = _fit([l for l in lines if l], "#Sejm #interpelacje")
    alt = (f"Jak {name} odpowiada na interpelacje i zapytania poselskie: {t['received']} pytań, "
           f"{pct(t['answered'] / (t['received'] or 1))} z odpowiedzią, mediana {t['median']} dni, "
           f"{t['late']} odpowiedzi po terminie, {t['prolonged']} przedłużeń, {t['overdue']} bez odpowiedzi po terminie. sejmomat.pl")
    return caption, alt


def make(days):
    from .build import build_context
    from .social import WARSAW
    from .card import SERIES_TAG, club_labels, club_term, minister, mp_term, render
    from .social import summary_post
    ctx = build_context()
    rows = {r["mp"]["id"]: r for r in ctx["mp_rows"]}
    ids = order(ctx["mp_rows"])
    clubs = sorted((c for c in ctx["club_rows"] if c["current"] and c["members"]), key=lambda c: -len(c["members"]))
    Q = ctx["questions_summary"]
    ministers = [t for t in Q["recipients"] if t["received"] >= MIN_QUESTIONS]
    label = club_labels(ctx["club_rows"])
    summaries = {s["day"]: s for s in ctx["summaries"]}
    state = _state()
    done = {int(k): v for k, v in state.get("adoz", {}).items()}
    today = datetime.now(WARSAW).date()
    # what is still to post, as it would go out from today; days already past show what did go out
    before = sum(1 for d in done.values() if d < today.isoformat())
    todo = queue(ids, rows, state) + [i for i, d in done.items() if d == today.isoformat()]
    ahead = schedule(before, sorted(todo, key=ids.index), today, max(days)) if max(days) >= today else {}
    for day in days:
        day_ids = ahead.get(day) or [i for i, d in done.items() if d == day.isoformat()]
        mps = [(i, ids.index(i) + 1) for i in day_ids]
        club, mn = plan(day, clubs, ministers)
        posts = []   # (file name, image, caption, alt)
        yesterday = (day - timedelta(days=1)).isoformat()
        if yesterday in summaries:
            s = summaries[yesterday]
            # the headline without the link (see the module's note on links)
            posts.append(("podsumowanie-dnia", render(s), s["caption"].split("\n\n")[0], s["alt"]))
        for mp_id, place in mps:
            r = rows.get(mp_id)
            if not r or not r["mp"].get("active"):
                continue  # left the Sejm since the series began
            caption, alt = mp_post(r, place, len(ids))
            posts.append((f"posel-{place:03d}-{mp_id}", mp_term(r, photo(mp_id), tag=SERIES_TAG), caption, alt))
        if club:
            caption, alt = club_post(club, label(club["id"]), ctx["by_proposer"].get(club["id"], []))
            posts.append((f"klub-{club['slug']}", club_term(club, ctx["by_proposer"].get(club["id"], []), label), caption, alt))
        if mn:
            caption, alt = minister_post(mn, Q["deadline"])
            posts.append(("minister", minister(mn, Q["deadline"]), caption, alt))
        folder = OUT / day.isoformat()
        folder.mkdir(parents=True, exist_ok=True)
        notes = []
        for n, (name, img, caption, alt) in enumerate(posts, 1):
            file = f"{n:02d}-{name}.png"
            img.save(folder / file, optimize=True)
            notes.append(f"=== {file}\n\n{caption}\n\n--- Opis obrazka (alt):\n{alt}\n")
        (folder / "posts.txt").write_text("\n".join(notes) or "Brak postów na ten dzień.\n", encoding="utf-8")
        print(f"{folder.relative_to(OUT.parent)}: {len(posts)} post(s)")


def _png(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def post(env=os.environ, dry_run=False, now=None):
    """Post the A-to-Z MPs due now on every service with credentials (social.PLATFORMS), recording them in
    data/social.json: per service "mp:<id>" (the post), and "adoz" (id -> the day it went out). A run before
    LATE_RUN_HOUR posts one MP, a later one the rest of the day's share. Returns False if a post failed."""
    from .build import build_context
    from .card import SERIES_TAG, mp_term
    from .social import PLATFORMS, POST_GAP, STATE, WARSAW
    now = now or datetime.now(WARSAW)
    today = now.date()
    state = _state()
    done = state.setdefault("adoz", {})
    posted_today = sum(1 for d in done.values() if d == today.isoformat())
    if not SERIES_START <= today <= SERIES_END:
        print(f"the series runs {SERIES_START} to {SERIES_END}: nothing to post on {today}")
        return True
    ctx = build_context()
    rows = {r["mp"]["id"]: r for r in ctx["mp_rows"]}
    ids = order(ctx["mp_rows"])
    todo = queue(ids, rows, state)
    share = due_today(len(done) - posted_today, len(todo) + posted_today, today)
    n = max(0, share - posted_today)
    if now.hour < LATE_RUN_HOUR:
        n = min(n, 1)
    print(f"{len(todo)} MPs left, {(SERIES_END - today).days + 1} days to {SERIES_END}; "
          f"today's share {share}, posted {posted_today}, posting {n} now")
    active = {name: fn for name, (keys, fn) in PLATFORMS.items() if all(env.get(k) for k in keys)}
    if not active:
        print("no credentials set: nothing to post to (showing what is due)")
        dry_run = True
    ok = True
    for k, mp_id in enumerate(todo[:n]):
        place = ids.index(mp_id) + 1
        r = rows[mp_id]
        caption, alt = mp_post(r, place, len(ids))
        img = mp_term(r, photo(mp_id), tag=SERIES_TAG)
        if dry_run:
            name = f"posel-{place:03d}-{mp_id}.png"
            OUT.mkdir(exist_ok=True)
            img.save(OUT / name)
            print(f"--- would post {SERIES_TAG} {place}/{len(ids)} ({r['mp']['firstLastName']}), image posts/{name}\n{caption}\n[alt: {alt}]")
            continue
        if k:
            time.sleep(POST_GAP)
        png, all_ok = _png(img), True
        for name, fn in active.items():
            key = f"mp:{mp_id}"
            if key in state.get(name, {}):
                continue   # went out here on an earlier run that failed elsewhere
            try:
                made = fn(caption, png, alt, (img.width, img.height), env)
            except Exception as e:
                ok = all_ok = False
                print(f"{name}: MP {mp_id} ({place}/{len(ids)}) failed: {e}", file=sys.stderr)
                continue
            state.setdefault(name, {})[key] = made
            print(f"{name}: posted {place}/{len(ids)} {r['mp']['firstLastName']} ({made})")
        if all_ok:
            done[str(mp_id)] = today.isoformat()
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return ok


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["post"]:
        dry = "--dry-run" in args or os.environ.get("SOCIAL_DRY_RUN") == "true"
    as_of = os.environ.get("SOCIAL_AS_OF") or next((a for a in args if a[:1].isdigit()), None)
    if as_of and not dry:
        sys.exit("a date (SOCIAL_AS_OF) only for a dry run: the real posts go out on their own day")
    # a dry run as if it were 18:00 on that day (the day's late run), to see a day ahead
    when = datetime.combine(date.fromisoformat(as_of), datetime.min.time()).replace(hour=18) if as_of else None
    if when:
        from .social import WARSAW
        when = when.replace(tzinfo=WARSAW)
    sys.exit(0 if post(dry_run=dry, now=when) else 1)
    first = date.fromisoformat(next((a for a in args if a[:1].isdigit()), date.today().isoformat()))
    n = int(args[args.index("--days") + 1]) if "--days" in args else 1
    make([first + timedelta(days=k) for k in range(n)])
