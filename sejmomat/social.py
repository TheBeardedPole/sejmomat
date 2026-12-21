"""Social media posts from the voting data: a summary of each voting day, and a post per law decided.

    python -m sejmomat.social              # print the latest day's posts (reads data/)
    python -m sejmomat.social 2026-10-08   # a given day
    python -m sejmomat.social post         # publish the newest summaries not posted yet
    python -m sejmomat.social post --dry-run

The posts are filled-in templates: every number and name comes straight from
the data, nothing is paraphrased or written by a language model. The build
puts them in api/v1/summaries.json and on the page podsumowania.html, and
draws each day as an image (card.py) with the site's address in its footer.

"post" reads that published file, so it needs neither data/ nor anything
outside the standard library. It publishes one post per day (the image with
a short caption and a link) to the services whose credentials are in the
environment (see PLATFORMS) and records what went out in data/social.json,
so a day is never posted twice.
"""
import base64
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .analysis import MIN_CLUB_VOTERS
from .clubs import NO_CLUB, label as club_label, short as club_short
from .config import DATA, SITE_URL
from .i18n import MONTHS

LIMIT = 280        # the tighter of the services' limits (X), counted as in weight()
RECENT_DAYS = 10   # voting days kept in summaries.json and on the page
# A day is ready to post once it is over, or once this long has passed since
# its last vote (a voting block has no gaps like that).
SETTLED_AFTER = timedelta(hours=2)
POST_MAX_AGE = 3   # days; older summaries are never posted (e.g. on the first run)
STATE = DATA / "social.json"
CARD_DIR = "dane/podsumowania"   # the images, within the site
ALT_LIMIT = 1000                 # the tighter of the services' limits on an image's description (X)
WARSAW = ZoneInfo("Europe/Warsaw")

LAW_RE = re.compile(r"projek\w*\s+ustawy", re.I)
RESOLUTION_RE = re.compile(r"projek\w*\s+uchwały", re.I)
# A law is "contested" when at least this share of the votes cast was not for it.
CONTESTED_SHARE = 0.2
PROPOSER_ROWS = 7
# how clubs lined up in a vote: key in "lines", label
LINE_LABELS = (("Y", "Za"), ("N", "Przeciw"), ("A", "Wstrzymali się"), ("split", "Podzieleni"))
# A post per law decided (bill_posts): its images within the site, how long after its last vote it goes
# out (a run of amendments and the vote on the whole come minutes apart), the adopted amendments listed
# on its card, and the pause between posts in one run (a dozen at once looks like spam to the services).
BILL_DIR = "dane/podsumowania/glosowania"
BILL_SETTLED_AFTER = timedelta(minutes=30)
BILL_AMEND_ROWS = 6
POST_GAP = 20


def weight(text):
    """Length of a post as X counts it: a link is 23, most letters 1, emoji
    and other symbols 2. Every code point of an emoji is counted, so this is
    never below the real figure."""
    n = 0
    for i, part in enumerate(re.split(r"(https?://\S+)", text)):
        if i % 2:
            n += 23
            continue
        for ch in part:
            o = ord(ch)
            n += 1 if o <= 0x10FF or 0x2000 <= o <= 0x200D or 0x2010 <= o <= 0x201F or 0x2032 <= o <= 0x2037 else 2
    return n


def shorten(text, room):
    """Cut at a word boundary so that the text weighs at most `room`."""
    if weight(text) <= room:
        return text
    words = text.split()
    while len(words) > 1 and weight(" ".join(words) + "…") > room:
        words.pop()
    return " ".join(words).rstrip(",;:-–") + "…"


def short_title(title):
    """"Rządowy projekt ustawy o zmianie ustawy o X oraz niektórych innych
    ustaw." -> "zmiana ustawy o X"; a new law -> "ustawa o X"."""
    t = (title or "").strip().rstrip(".")
    t = re.sub(r"\s+oraz niektórych innych ustaw$", "", t)
    m = re.search(r"projek\w*\s+(ustawy|uchwały)\s+(.*)", t, re.I | re.S)
    if not m:
        return t
    kind, rest = m[1].lower(), m[2]
    if kind == "ustawy" and rest.startswith("o zmianie "):
        return "zmiana " + rest[len("o zmianie "):]
    if kind == "ustawy" and rest.startswith("budżetowej "):
        return "ustawa budżetowa " + rest[len("budżetowej "):]
    # the nominative is safe only before "o ...", "w sprawie ..." or "- Kodeks ..."
    if re.match(r"(o|w sprawie)\s|[-–]\s", rest):
        return ("ustawa " if kind == "ustawy" else "uchwała ") + rest
    return f"projekt {kind} {rest}"


def day_label(day):
    d = datetime.fromisoformat(day)
    return f"{d.day} {MONTHS['pl'][d.month - 1]}"


def club_lines(v):
    """Clubs by how they voted, largest first: {"Y": [...], "N": [...], "A":
    [...], None: [clubs with no majority choice]}."""
    out = {"Y": [], "N": [], "A": [], None: []}
    cast = lambda c: c["Y"] + c["N"] + c["A"]
    for club, c in sorted(v["clubs"].items(), key=lambda kv: (-cast(kv[1]), kv[0])):
        if club not in NO_CLUB and cast(c) >= MIN_CLUB_VOTERS:
            out[c["line"]].append(club_short(club))
    return out


def summarize(ctx, day, votes):
    """Facts and posts for one day's votes (in voting order), or None when
    nothing but procedural votes took place."""
    def title(v):
        bill = ctx["bill_by_root"].get(v["bill"])
        return bill["title"] if bill else v["agenda"]

    whole = {}
    for v in votes:  # the last vote on the whole bill is the one that settled it
        if v["motion"] and v["motion"][0] == "final":
            whole[v["bill"] or v["agenda"]] = v
    laws = [v for v in whole.values() if LAW_RE.search(title(v))]
    resolutions = [v for v in whole.values() if RESOLUTION_RE.search(title(v)) and v not in laws]
    rejected = [v for v in laws if not v["passed"]] + [
        v for v in votes if v["motion"] and v["motion"][0] == "reject_bill" and v["passed"]]
    amend = [v for v in votes if v["amendments"]]
    adopted = [v for v in amend if v["outcome_class"] == "adopted"]
    if not (laws or resolutions or rejected or amend):
        return None

    # each club among a voting's proposers is credited once for that voting
    proposers = defaultdict(Counter)
    for v in amend:
        for club in v["proposer"]["clubs"]:
            proposers[club]["voted"] += 1
            proposers[club]["adopted"] += v["outcome_class"] == "adopted"
    cast = lambda v: v["yes"] + v["no"] + v["abstain"]
    contested = min((v for v in laws if cast(v) and v["no"] + v["abstain"] >= CONTESTED_SHARE * cast(v)),
                    key=lambda v: (abs(v["yes"] - v["no"]), v["votingNumber"]), default=None)
    sitting = votes[-1]["sitting"]
    out = {
        "day": day, "sitting": sitting, "url": f"{SITE_URL}posiedzenie/{sitting}.html",
        "lastVote": max(v["date"] for v in votes),
        "votes": len(votes), "lawsPassed": sum(1 for v in laws if v["passed"]),
        "resolutionsPassed": sum(1 for v in resolutions if v["passed"]), "billsRejected": len(rejected),
        "amendmentVotes": len(amend), "amendmentVotesAdopted": len(adopted),
        "againstCommitteeRecommendation": sum(1 for v in votes if v["against_rec"]),
        "mostContestedLaw": contested and {
            "sitting": contested["sitting"], "votingNumber": contested["votingNumber"], "title": title(contested),
            "passed": contested["passed"], "yes": contested["yes"], "no": contested["no"],
            "abstain": contested["abstain"], "lines": {k or "split": c for k, c in club_lines(contested).items() if c}},
        "amendmentProposers": [
            {"proposer": club, "adopted": c["adopted"], "voted": c["voted"]}
            for club, c in sorted(proposers.items(), key=lambda kv: (
                kv[0] == "(nieustalony)", -kv[1]["adopted"], -kv[1]["voted"], kv[0]))],
    }
    out["bills"] = bill_posts(ctx, votes)
    out["posts"] = thread(out)
    # no link in any post (links cut a post's reach); the image names sejmomat.pl in its footer
    out["single"] = summary_post(out)
    # for the post that carries the image (card.py): what to write next to
    # it, and the image's description for people who cannot see it
    out["caption"] = headline(out)
    out["alt"] = alt_text(out)
    return out


def figures(s):
    """The day's figures that are not zero: (emoji, text)."""
    rows = [("🗳️", f"Głosowania: {s['votes']}"),
            ("✅", s["lawsPassed"] and f"Uchwalone ustawy: {s['lawsPassed']}"),
            ("📜", s["resolutionsPassed"] and f"Podjęte uchwały: {s['resolutionsPassed']}"),
            ("❌", s["billsRejected"] and f"Odrzucone projekty ustaw: {s['billsRejected']}"),
            ("✏️", s["amendmentVotes"] and
             f"Głosowania nad poprawkami: {s['amendmentVotes']}, w tym przyjęte: {s['amendmentVotesAdopted']}"),
            ("⚖️", s["againstCommitteeRecommendation"] and
             f"Rozstrzygnięcia wbrew rekomendacji komisji: {s['againstCommitteeRecommendation']}")]
    return [r for r in rows if r[1]]


def headline(s):
    return f"🏛️ #Sejm, {day_label(s['day'])}: podsumowanie dnia"


def summary_post(s):
    return f"{headline(s)}\n\n" + "\n".join(f"{emoji} {text}" for emoji, text in figures(s))


def alt_text(s):
    """What the image shows, in plain sentences."""
    parts = [f"Podsumowanie dnia w Sejmie, {day_label(s['day'])} {s['day'][:4]} ({s['sitting']}. posiedzenie)",
             *(text for _, text in figures(s))]
    law = s["mostContestedLaw"]
    if law:
        parts.append(f"Najbardziej sporne głosowanie nad ustawą: {short_title(law['title'])}: {law['yes']} za, "
                     f"{law['no']} przeciw, {law['abstain']} wstrzymujących się"
                     + ("" if law["passed"] else ", projekt odrzucony"))
        parts += [f"{label}: {', '.join(law['lines'][k])}" for k, label in LINE_LABELS if law["lines"].get(k)]
    rows = s["amendmentProposers"]
    if any(r["proposer"] != "(nieustalony)" for r in rows):
        parts.append("Czyje poprawki przeszły (przyjęte/głosowane): " + ", ".join(
            f"{club_short(r['proposer'])} {r['adopted']}/{r['voted']}" for r in rows[:PROPOSER_ROWS]))
    text = ". ".join(parts) + ". sejmomat.pl"
    return text if len(text) <= ALT_LIMIT else text[:ALT_LIMIT - 1].rsplit(" ", 1)[0] + "…"


def contested_post(law):
    abstained = "wstrzymał się" if law["abstain"] == 1 else "wstrzymało się"
    tail = (f"\n\n{law['yes']} za, {law['no']} przeciw, {law['abstain']} {abstained}."
            f"{'' if law['passed'] else ' Projekt odrzucony.'}\n"
            + "\n".join(f"{label}: {', '.join(law['lines'][k])}" for k, label in LINE_LABELS if law["lines"].get(k)))
    head = "Najbardziej sporne głosowanie nad ustawą:\n"
    return head + shorten(short_title(law["title"]), LIMIT - weight(head) - weight(tail)) + tail


def proposers_post(rows):
    head = "✏️ Czyje poprawki przeszły? (przyjęte / głosowane)\n\n"
    shown = rows[:PROPOSER_ROWS]
    lines = [f"{shorten(club_short(r['proposer']), 60)}: {r['adopted']}/{r['voted']}" for r in shown]
    rest = rows[PROPOSER_ROWS:]
    if rest:
        lines.append(f"pozostali: {sum(r['adopted'] for r in rest)}/{sum(r['voted'] for r in rest)}")
    while weight(head + "\n".join(lines)) > LIMIT:
        lines.pop()
    return head + "\n".join(lines)


def thread(s):
    """The day as a thread: summary, the most contested law, whose amendments
    passed. No links (the image carries the address)."""
    posts = [summary_post(s)]
    if s["mostContestedLaw"]:
        posts.append(contested_post(s["mostContestedLaw"]))
    # worth a post only if at least one proposer is known
    if any(r["proposer"] != "(nieustalony)" for r in s["amendmentProposers"]):
        posts.append(proposers_post(s["amendmentProposers"]))
    return posts


def bill_posts(ctx, votes):
    """A post for each law the day decided, in voting order: passed or rejected in the vote on the
    whole, rejected at first reading, or (no such vote) a run on the Senate's amendments. Each with
    its result, the amendments voted on and adopted (and whose), how the clubs voted, the caption and
    the images' descriptions. Resolutions are left out: most are commemorations passed unanimously."""
    groups = defaultdict(list)
    for v in votes:
        if v.get("bill") or v.get("agenda"):
            groups[v.get("bill") or v["agenda"]].append(v)
    out = []
    for vs in groups.values():
        bill = ctx["bill_by_root"].get(vs[0].get("bill")) if vs[0].get("bill") else None
        title = (bill or {}).get("title") or vs[0]["agenda"]
        if not LAW_RE.search(title or ""):
            continue
        kind_of = lambda v: v["motion"] and v["motion"][0]
        final = [v for v in vs if kind_of(v) == "final"]
        first = [v for v in vs if kind_of(v) == "reject_bill" and v["passed"]]
        senate_reject = [v for v in vs if kind_of(v) == "reject_senate"]
        veto = [v for v in vs if kind_of(v) == "veto"]
        amend = [v for v in vs if v["amendments"]]
        senate = bool(amend) and all(v["senate"] for v in amend)
        decide = (final or first or senate_reject or veto or [None])[-1]
        if not decide and not senate:
            continue   # amendments voted, the vote on the whole still to come
        # what was decided, and what "za" meant in the deciding vote (BILL_YES): in a motion to reject,
        # for rejection; on the Senate's motion to reject a law, for rejecting that motion (the law stays);
        # on a veto, for overriding it
        if decide in final:
            result = "passed" if decide["passed"] else "rejected"
        elif decide in first:
            result = "rejected_first"
        elif decide in senate_reject:
            result = "senate_kept" if decide["passed"] else "senate_dropped"
        elif decide in veto:
            result = "veto_overridden" if decide["passed"] else "veto_upheld"
        else:
            result = "senate"
        adopted = [v for v in amend if v["outcome_class"] == "adopted"]
        item = {
            "key": f"{vs[0]['sitting']}-{(decide or amend[-1])['votingNumber']}", "sitting": vs[0]["sitting"],
            "day": vs[0]["date"][:10], "votingNumber": (decide or amend[-1])["votingNumber"],
            "lastVote": max(v["date"] for v in vs), "title": title, "short": short_title(title), "result": result,
            "yesWord": BILL_YES.get(result, "za"),
            "yes": decide and decide["yes"], "no": decide and decide["no"], "abstain": decide and decide["abstain"],
            "amendmentVotes": len(amend), "amendmentVotesAdopted": len(adopted),
            "adopted": [{"what": (v.get("topic") or "poprawka").strip().rstrip("."),
                         "by": club_short(v["proposer"]["label"]) if v.get("proposer") else None} for v in adopted],
            "clubs": [] if not decide else [
                {"club": club_short(c), "Y": x["Y"], "N": x["N"], "A": x["A"], "line": x["line"] or "split"}
                for c, x in sorted(decide["clubs"].items(), key=lambda kv: -(kv[1]["Y"] + kv[1]["N"] + kv[1]["A"]))
                if c not in NO_CLUB and x["Y"] + x["N"] + x["A"] >= MIN_CLUB_VOTERS],
            "lines": {} if not decide else {k or "split": c for k, c in club_lines(decide).items() if c},
        }
        # its page's short address (sejmomat.pl/<root print>, printed on the images: a link in the post costs
        # 13 times as much on X and cuts its reach), and its AI summary, whatever the result (data/ai/bills.json)
        root = vs[0].get("bill")
        item["link"] = f"sejmomat.pl/{root}" if root else None
        ai = (bill or {}).get("ai") or {}
        if ai.get("summary") and not ai.get("insufficient"):
            item["ai"] = ai["summary"]
        item["caption"] = bill_caption(item)
        item["alts"] = bill_alts(item)
        out.append(item)
    return out


BILL_HEAD = {"passed": "✅ #Sejm uchwalił ustawę", "rejected": "❌ #Sejm odrzucił projekt ustawy",
             "rejected_first": "❌ #Sejm odrzucił w pierwszym czytaniu projekt", "senate": "📨 #Sejm o poprawkach Senatu",
             "senate_kept": "✅ #Sejm odrzucił wniosek Senatu o odrzucenie ustawy", "senate_dropped": "❌ Ustawa upada: #Sejm przyjął wniosek Senatu o jej odrzuceniu",
             "veto_overridden": "✅ #Sejm odrzucił weto Prezydenta", "veto_upheld": "❌ Weto Prezydenta utrzymane"}
# results that leave a law standing: their posts carry its AI summary (social.bill_posts, card.bill_result)
BILL_KEPT = {"passed", "senate", "senate_kept", "veto_overridden"}
# what "za" meant where it did not mean for the law (social.bill_posts): said in the post, on its cards
BILL_YES = {"rejected_first": "za odrzuceniem", "senate_kept": "za odrzuceniem wniosku Senatu",
            "senate_dropped": "za odrzuceniem wniosku Senatu", "veto_overridden": "za odrzuceniem weta",
            "veto_upheld": "za odrzuceniem weta"}


def bill_caption(b):
    """The post: what was decided, the vote, the amendments, and (if it fits) how the clubs lined up."""
    head = f"{BILL_HEAD[b['result']]}: "
    lines = []
    if b["yes"] is not None:
        lines.append(f"🗳️ {b['yes']} {b.get('yesWord', 'za')}, {b['no']} przeciw, {b['abstain']} wstrz.")
    if b["amendmentVotes"]:
        noun = "Poprawki Senatu" if b["result"] == "senate" else "Poprawki"
        lines.append(f"✏️ {noun}: przyjęte {b['amendmentVotesAdopted']} z {b['amendmentVotes']}")
    yes_label = b.get("yesWord", "za")[:1].upper() + b.get("yesWord", "za")[1:]
    sides = " · ".join(f"{yes_label if k == 'Y' else label}: {', '.join(b['lines'][k])}"
                       for k, label in LINE_LABELS[:3] if b["lines"].get(k))
    body = "\n".join(lines)
    # the law's name whole if it can be; the clubs' line only if it then fits (the image shows them)
    room = LIMIT - weight(head) - (weight("\n" + body) if body else 0)
    text = head + shorten(b["short"], max(40, room)) + ("\n" + body if body else "")
    if sides and weight(text + "\n" + sides) <= LIMIT:
        text += "\n" + sides
    return text if weight(text) <= LIMIT else shorten(text, LIMIT)


def bill_alts(b):
    """The images' descriptions: the result card, and the clubs' card when there is one."""
    what = {"passed": "Ustawa uchwalona", "rejected": "Projekt ustawy odrzucony",
            "rejected_first": "Projekt ustawy odrzucony w pierwszym czytaniu", "senate": "Poprawki Senatu",
            "senate_kept": "Wniosek Senatu o odrzucenie ustawy odrzucony, ustawa zostaje",
            "senate_dropped": "Ustawa odrzucona na wniosek Senatu", "veto_overridden": "Weto Prezydenta odrzucone",
            "veto_upheld": "Weto Prezydenta utrzymane"}[b["result"]]
    one = [f"{what}: {b['short']} ({b['sitting']}. posiedzenie Sejmu, głosowanie nr {b['votingNumber']})"]
    if b["yes"] is not None:
        one.append(f"{b['yes']} {b.get('yesWord', 'za')}, {b['no']} przeciw, {b['abstain']} wstrzymujących się")
    if b["amendmentVotes"]:
        one.append(f"Przyjęte poprawki: {b['amendmentVotesAdopted']} z {b['amendmentVotes']}"
                   + "".join(f"; {a['what']}" + (f" ({a['by']})" if a["by"] else "") for a in b["adopted"][:BILL_AMEND_ROWS]))
    alts = [". ".join(one) + ". sejmomat.pl"]
    if b["clubs"]:
        alts.append("Jak głosowały kluby: " + "; ".join(
            f"{c['club']}: {c['Y']} {b.get('yesWord', 'za')}, {c['N']} przeciw, {c['A']} wstrz." for c in b["clubs"]) + ". sejmomat.pl")
    return [a if len(a) <= ALT_LIMIT else a[:ALT_LIMIT - 1].rsplit(" ", 1)[0] + "…" for a in alts]


def summaries(ctx, limit=RECENT_DAYS):
    """Summaries of the latest voting days, newest first."""
    days = defaultdict(list)
    for v in ctx["by_id"].values():
        days[v["date"][:10]].append(v)
    out = []
    for day in sorted(days, reverse=True):
        s = summarize(ctx, day, sorted(days[day], key=lambda v: (v["date"], v["votingNumber"])))
        if s:
            out.append(s)
        if len(out) == limit:
            break
    return out


# ------------------------------------------------------------- publishing

def _request(url, body, headers):
    """POST JSON (or raw bytes, with their own Content-Type); the JSON answer."""
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method="POST", headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            answer = r.read()
            return json.loads(answer) if answer.strip() else {}
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{url}: HTTP {e.code} {e.read().decode(errors='replace')[:500]}") from None


# X signs in with OAuth 2.0 (OAuth 1.0a keys are not given to new apps, and end on 31 January 2027):
# the app's Client ID and Secret, and a refresh token that buys a two-hour access token. X answers each
# refresh with a new refresh token and the old one stops working, so the new one is kept, encrypted
# with X_TOKEN_KEY, in data/x_token.enc (committed with data/social.json); X_REFRESH_TOKEN is only the
# first one, from the developer console.
X_KEYS = ("X_CLIENT_ID", "X_CLIENT_SECRET")
X_TOKEN_FILE = DATA / "x_token.enc"
X_SCOPES = {"tweet.read", "tweet.write", "users.read", "media.write", "offline.access"}
_x = {}   # this run's access token and the scopes it was granted


def _x_base(env):
    return (env.get("X_API_URL") or "https://api.x.com").rstrip("/")


def _crypt(text, key, decrypt=False):
    """AES-256 by openssl, the key from the environment (not the command line, which others can see)."""
    cmd = ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-salt", "-base64", "-A", "-pass", "env:X_TOKEN_KEY"]
    out = subprocess.run(cmd + (["-d"] if decrypt else []), input=text.encode(), capture_output=True, check=True,
                         env={**os.environ, "X_TOKEN_KEY": key})
    return out.stdout.decode().strip()


def x_refresh_token(env):
    """The refresh token to use: the one kept last (data/x_token.enc), else the first one (X_REFRESH_TOKEN)."""
    if env.get("X_TOKEN_KEY") and X_TOKEN_FILE.exists():
        return _crypt(X_TOKEN_FILE.read_text(encoding="utf-8").strip(), env["X_TOKEN_KEY"], decrypt=True)
    return (env.get("X_REFRESH_TOKEN") or "").strip()


def x_access(env):
    """This run's access token, refreshed once; the new refresh token kept at once, before anything
    else can fail (the old one is spent)."""
    if "token" not in _x:
        refresh = x_refresh_token(env)
        if not refresh:
            raise RuntimeError("no refresh token (X_REFRESH_TOKEN, or data/x_token.enc with X_TOKEN_KEY)")
        cid, secret = env["X_CLIENT_ID"].strip(), env["X_CLIENT_SECRET"].strip()
        body = urllib.parse.urlencode({"grant_type": "refresh_token", "refresh_token": refresh, "client_id": cid}).encode()
        got = _request(f"{_x_base(env)}/2/oauth2/token", body, {
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": "Basic " + base64.b64encode(f"{cid}:{secret}".encode()).decode()})
        if got.get("refresh_token"):
            if env.get("X_TOKEN_KEY"):
                X_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
                X_TOKEN_FILE.write_text(_crypt(got["refresh_token"], env["X_TOKEN_KEY"]) + "\n", encoding="utf-8")
            else:
                print("x: X_TOKEN_KEY not set: the new refresh token is not kept, the next run cannot sign in", file=sys.stderr)
        _x.update(token=got["access_token"], scope=got.get("scope", ""))
    return _x["token"]


def check_x(env):
    """Who the X login is and what it may do: (username, the scopes granted), from one read
    (GET /2/users/me), nothing posted."""
    url = f"{_x_base(env)}/2/users/me"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {x_access(env)}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())["data"]["username"], _x.get("scope", "")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{url}: HTTP {e.code} {e.read().decode(errors='replace')[:500]}") from None


def post_x(text, image, alt, size, env):
    """Publish a post on X, with the image (PNG bytes) if there is one;
    returns the post's id."""
    base = _x_base(env)
    call = lambda path, body: _request(f"{base}{path}", body, {"Authorization": f"Bearer {x_access(env)}"})
    body = {"text": text}
    ids = []
    for png, description, _ in _shots(image, alt, size):
        media = call("/2/media/upload", {"media": base64.b64encode(png).decode(), "media_category": "tweet_image"})["data"]["id"]
        try:
            call("/2/media/metadata", {"id": media, "metadata": {"alt_text": {"text": description}}})
        except Exception as e:  # a missing description is no reason to hold the post back
            print(f"x: image description not set: {e}", file=sys.stderr)
        ids.append(media)
    if ids:
        body["media"] = {"media_ids": ids}
    return call("/2/tweets", body)["data"]["id"]


VIDEO_CHUNK = 4 * 1024 * 1024   # X's chunked upload: at most 5 MB a segment (8 MB the server's limit)


def post_x_video(text, path, env, poll=time.sleep):
    """Publish a post on X with a video (an MP4 file): X's chunked upload (initialize, append the file in
    segments, finalize, wait for processing), then the post. Returns the post's id. Needs media.write."""
    base = _x_base(env)
    auth = lambda: {"Authorization": f"Bearer {x_access(env)}"}
    data = Path(path).read_bytes()
    media = _request(f"{base}/2/media/upload/initialize",
                     {"media_type": "video/mp4", "total_bytes": len(data), "media_category": "tweet_video"}, auth())["data"]["id"]
    for i in range(0, len(data), VIDEO_CHUNK):
        boundary = "----sejmomat" + secrets_hex()
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"segment_index\"\r\n\r\n{i // VIDEO_CHUNK}\r\n"
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"media\"; filename=\"video.mp4\"\r\n"
                f"Content-Type: application/octet-stream\r\n\r\n").encode() + data[i:i + VIDEO_CHUNK] + f"\r\n--{boundary}--\r\n".encode()
        _request(f"{base}/2/media/upload/{media}/append", body, {**auth(), "Content-Type": f"multipart/form-data; boundary={boundary}"})
    info = (_request(f"{base}/2/media/upload/{media}/finalize", b"", {**auth(), "Content-Type": "application/json"})
            .get("data") or {}).get("processing_info")
    for _ in range(120):   # processing: pending, in_progress, then succeeded or failed
        if not info or info.get("state") == "succeeded":
            break
        if info.get("state") == "failed":
            raise RuntimeError(f"X could not process the video: {info}")
        poll(max(1, int(info.get("check_after_secs") or 2)))
        req = urllib.request.Request(f"{base}/2/media/upload?command=STATUS&media_id={media}", headers=auth())
        with urllib.request.urlopen(req, timeout=60) as r:
            info = (json.loads(r.read()).get("data") or {}).get("processing_info")
    else:
        raise RuntimeError("X did not finish processing the video in time")
    return _request(f"{base}/2/tweets", {"text": text, "media": {"media_ids": [media]}}, auth())["data"]["id"]


def secrets_hex():
    return os.urandom(8).hex()


def _shots(image, alt, size):
    """[(png, alt, size)]: a post's images, from one (bytes) or several (lists), at most 4 (both services' limit)."""
    if not image:
        return []
    if isinstance(image, bytes):
        return [(image, alt, size)]
    return [(png, a, sz) for png, a, sz in zip(image, alt, size or [None] * len(image)) if png][:4]


BLUESKY_KEYS = ("BLUESKY_HANDLE", "BLUESKY_APP_PASSWORD")


def bluesky_facets(text):
    """Links and #tags are plain text on Bluesky unless marked, by position
    in the UTF-8 bytes of the post."""
    facets = []
    for m in re.finditer(r"https?://\S+|#\w+", text):
        start = len(text[:m.start()].encode())
        feature = ({"$type": "app.bsky.richtext.facet#tag", "tag": m[0][1:]} if m[0].startswith("#")
                   else {"$type": "app.bsky.richtext.facet#link", "uri": m[0]})
        facets.append({"index": {"byteStart": start, "byteEnd": start + len(m[0].encode())}, "features": [feature]})
    return facets


def post_bluesky(text, image, alt, size, env):
    """Publish a post on Bluesky, with the image (PNG bytes) if there is one;
    returns the post's address (an at:// URI)."""
    host = (env.get("BLUESKY_HOST") or "https://bsky.social").rstrip("/")
    session = _request(f"{host}/xrpc/com.atproto.server.createSession",
                       {"identifier": env["BLUESKY_HANDLE"], "password": env["BLUESKY_APP_PASSWORD"]}, {})
    auth = {"Authorization": f"Bearer {session['accessJwt']}"}
    record = {"$type": "app.bsky.feed.post", "text": text, "langs": ["pl"],
              "createdAt": datetime.now(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
              "facets": bluesky_facets(text)}
    shots = []
    for png, description, sz in _shots(image, alt, size):
        blob = _request(f"{host}/xrpc/com.atproto.repo.uploadBlob", png, {**auth, "Content-Type": "image/png"})["blob"]
        shot = {"alt": description, "image": blob}
        if sz:
            shot["aspectRatio"] = {"width": sz[0], "height": sz[1]}
        shots.append(shot)
    if shots:
        record["embed"] = {"$type": "app.bsky.embed.images", "images": shots}
    return _request(f"{host}/xrpc/com.atproto.repo.createRecord",
                    {"repo": session["did"], "collection": "app.bsky.feed.post", "record": record}, auth)["uri"]


# name -> (environment variables that switch it on, function)
PLATFORMS = {"x": (X_KEYS, post_x), "bluesky": (BLUESKY_KEYS, post_bluesky)}


def settled(s, now):
    """Whether a day's summary can go out: the day is over in Warsaw, or its
    last vote is old enough for the voting block to be finished."""
    last = datetime.fromisoformat(s["lastVote"]).replace(tzinfo=WARSAW)
    return s["day"] < now.date().isoformat() or now - last >= SETTLED_AFTER


def due(items, posted, now):
    """Summaries to post now, oldest first: settled, recent, not posted yet."""
    oldest = (now.date() - timedelta(days=POST_MAX_AGE)).isoformat()
    return sorted((s for s in items if s["day"] >= oldest and s["day"] not in posted and settled(s, now)),
                  key=lambda s: s["day"])


def due_bills(items, posted, now):
    """Laws to post now, in voting order: their day recent, their last vote BILL_SETTLED_AFTER old
    (the run of amendments over), not posted yet (kept as "bill:<key>")."""
    oldest = (now.date() - timedelta(days=POST_MAX_AGE)).isoformat()
    out = []
    for s in sorted(items, key=lambda s: s["day"]):
        for b in s.get("bills", []):
            last = datetime.fromisoformat(b["lastVote"]).replace(tzinfo=WARSAW)
            if b["day"] >= oldest and f"bill:{b['key']}" not in posted and now - last >= BILL_SETTLED_AFTER:
                out.append(b)
    return out


# GitHub's runners cannot always reach the hosting ("Network is unreachable", a 403 for a while: December 2026). The
# workflow hands over the files its update built (SOCIAL_SITE_DIR, a copy of part of site/), and what is not there is
# fetched with retries, waits RETRY_WAITS seconds apart.
RETRY_WAITS = (30, 90, 180)
_unreachable = False


def _fetch(url, waits=RETRY_WAITS):
    """The bytes at one of the site's addresses: from SOCIAL_SITE_DIR when it holds the file, else over the network,
    tried again after each of `waits` (the last error raised)."""
    base, local = SITE_URL or "https://sejmomat.pl/", os.environ.get("SOCIAL_SITE_DIR")
    if local and url.startswith(base) and (path := Path(local) / url[len(base):].split("?")[0]).is_file():
        return path.read_bytes()
    global _unreachable
    for wait in (*(() if _unreachable else waits), None):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.read()
        except (urllib.error.URLError, OSError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code == 404:
                raise
            if wait is None:
                _unreachable = True   # the rest are tried once: a day of 30 laws must not wait 5 minutes for each
                raise
            print(f"{url}: {e}; trying again in {wait} s", file=sys.stderr)
            time.sleep(wait)


def _images(b):
    """A law's images as PNG bytes (None for one that could not be fetched)."""
    out = []
    for url in b.get("images") or []:
        try:
            out.append(_fetch(url))
        except (urllib.error.URLError, ValueError) as e:
            print(f"{b['key']}: no image ({url}: {e})", file=sys.stderr)
            out.append(None)
    return out


def _image(s):
    """The day's image as PNG bytes, or None (the post then goes out as text)."""
    if not s.get("image"):
        return None
    try:
        return _fetch(s["image"])
    except (urllib.error.URLError, ValueError) as e:
        print(f"{s['day']}: no image ({s['image']}: {e}); posting text only", file=sys.stderr)
        return None


def publish(items, env=os.environ, dry_run=False, now=None, state_path=STATE):
    """Post what is due on every service with credentials. Returns False if
    a post failed (what did go out is recorded all the same)."""
    now = now or datetime.now(WARSAW)
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    active = {name: fn for name, (keys, fn) in PLATFORMS.items() if all(env.get(k) for k in keys)}
    if not active:
        print("no credentials set: nothing to post to (showing what is due)")
        dry_run, active = True, {"(none)": None}
    ok, images = True, {}
    if dry_run and "x" in active:
        # a manual run without publishing: the X login checked by a read (one user read), nothing posted
        try:
            user, scope = check_x(env)
            missing = X_SCOPES - set(scope.split())
            print(f"x: signed in as @{user}" + (f"; missing scopes: {' '.join(sorted(missing))} (make the token again with them)"
                                                if missing else "; can post with images"))
        except Exception as e:
            ok = False
            print(f"x: login check failed: {e}", file=sys.stderr)
            # what the keys look like, not what they are
            for k in (*X_KEYS, "X_REFRESH_TOKEN", "X_TOKEN_KEY"):
                v = env.get(k) or ""
                print(f"x: {k}: {len(v)} characters" + (", has spaces or line breaks" if any(c.isspace() for c in v) else ""), file=sys.stderr)
            print(f"x: kept token file: {'yes' if X_TOKEN_FILE.exists() else 'no'}", file=sys.stderr)
    first = True

    def record(name, key, made):
        state.setdefault(name, {})[key] = made
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    for name, fn in active.items():
        # each law decided, before the day's summary; POST_GAP seconds apart
        for b in due_bills(items, state.get(name, {}), now):
            if dry_run:
                print(f"--- {name}: would post law {b['key']}\n{b['caption']}\n[images: {', '.join(b.get('images') or ['none'])}]")
                continue
            if not first:
                time.sleep(POST_GAP)
            first = False
            pngs = _images(b)
            try:
                made = fn(b["caption"], pngs, b["alts"], b.get("imageSizes"), env)
            except Exception as e:
                ok = False
                print(f"{name}: law {b['key']} failed: {e}", file=sys.stderr)
                continue
            record(name, f"bill:{b['key']}", made)
            print(f"{name}: posted law {b['key']} ({made})")
        todo = due(items, state.get(name, {}), now)
        if not todo:
            print(f"{name}: no day summary due")
        for s in todo:
            if dry_run:
                print(f"--- {name}: would post {s['day']}\n{s['caption']}\n[image: {s.get('image') or 'none'}]\n[alt: {s['alt']}]")
                continue
            if s["day"] not in images:
                images[s["day"]] = _image(s)
            image = images[s["day"]]
            if not first:
                time.sleep(POST_GAP)
            first = False
            try:  # without the image, the one-post text summary says the same
                made = fn(s["caption"] if image else s["single"], image, s["alt"], s.get("imageSize"), env)
            except Exception as e:
                ok = False
                print(f"{name}: {s['day']} failed: {e}", file=sys.stderr)
                continue
            record(name, s["day"], made)
            print(f"{name}: posted {s['day']} ({made})")
    return ok


def _published():
    url = (SITE_URL or "https://sejmomat.pl/") + "api/v1/summaries.json"
    try:
        return json.loads(_fetch(url))
    except (urllib.error.URLError, OSError, ValueError) as e:
        sys.exit(f"cannot read {url}: {e}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["image"]:
        # one post with an image, by hand (.github/workflows/social-video.yml): image FILE "text" "alt text"
        path, text, alt = args[1], args[2], args[3] if len(args) > 3 else ""
        if weight(text) > LIMIT:
            sys.exit(f"text too long: {weight(text)}/{LIMIT}")
        dry = "--dry-run" in args or os.environ.get("SOCIAL_DRY_RUN") == "true"
        user, scope = check_x(os.environ)
        print(f"x: signed in as @{user}; image {Path(path).stat().st_size / 1e3:.0f} kB; text {weight(text)}/{LIMIT}")
        if dry:
            print(f"--- would post:\n{text}\n--- alt: {alt}")
            sys.exit(0)
        print(f"x: posted image ({post_x(text, Path(path).read_bytes(), alt, None, os.environ)})")
        sys.exit(0)
    if args[:1] == ["video"]:
        # one post with a video, by hand (.github/workflows/social-video.yml): video FILE "text"; without
        # publishing (SOCIAL_DRY_RUN or --dry-run) the login is checked and nothing is posted
        path, text = args[1], args[2]
        if weight(text) > LIMIT:
            sys.exit(f"text too long: {weight(text)}/{LIMIT}")
        dry = "--dry-run" in args or os.environ.get("SOCIAL_DRY_RUN") == "true"
        user, scope = check_x(os.environ)
        print(f"x: signed in as @{user}; video {Path(path).stat().st_size / 1e6:.1f} MB; text {weight(text)}/{LIMIT}")
        if dry:
            print(f"--- would post:\n{text}")
            sys.exit(0)
        print(f"x: posted video ({post_x_video(text, path, os.environ)})")
        sys.exit(0)
    if args[:1] == ["post"]:
        sys.exit(0 if publish(_published(), dry_run="--dry-run" in args or os.environ.get("SOCIAL_DRY_RUN") == "true") else 1)
    from .build import build_context  # needs data/ and the build's dependencies
    found = summaries(build_context(), limit=10 ** 6 if args else 1)
    chosen = next((s for s in found if not args or s["day"] == args[0]), None)
    if not chosen:
        sys.exit(f"no summary for {args[0] if args else 'the latest day'} (no votes on bills or amendments that day)")
    print("\n\n".join(f"[{weight(p)}/{LIMIT}]\n{p}" for p in chosen["posts"]))
