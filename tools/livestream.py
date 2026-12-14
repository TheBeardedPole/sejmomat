"""The Sejm's plenary stream with Sejmomat captions: the agenda item and the
latest vote with its result, as they come up on screen. Run on your own
computer (needs ffmpeg; ffplay for the preview window):

    python tools/livestream.py                       # live, ~150 s behind, preview window
    python tools/livestream.py --out obrady.mkv      # live, to a file
    python tools/livestream.py --at "2026-10-22 17:40"   # replay from that moment
    SEJMOMAT_RTMP=rtmp://a.rtmp.youtube.com/live2/KEY python tools/livestream.py --out rtmp

How it keeps in step: ffmpeg reads the stream from a start moment (live: now
minus --delay; replay: --at) at normal speed, so the picture shows start +
time elapsed. The captions follow that clock: a vote (from the Sejm's API,
about a minute after it is taken; hence the delay live) appears when the
picture reaches the moment it was taken, and for a vote on an amendment or a
minority motion a panel on the right shows what it changes in the bill (red
removed, green added; from the report prints in data/prints, as on the site's
vote pages). ffmpeg re-reads the caption files every frame; this script
rewrites them. The broadcast names a speaker only some seconds into their
speech (CAPTION_LAG, measured with tools/caption_lag.py), so the name caption
is read from a second reading of the stream LOOKAHEAD seconds ahead of the
picture, and the speaker's card starts when they begin to speak.

The Sejm's broadcast is public; before streaming it to a platform, check the
Sejm's terms for rebroadcasting its feed.
"""
import argparse
import array
import concurrent.futures
import json
import unicodedata
from collections import Counter
import os
import queue
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from itertools import zip_longest
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sejmomat import model  # noqa: E402
from sejmomat.model import link_amendments  # noqa: E402  (what an amendment changes, as on vote pages)
from live_overlay import H, W, Overlay  # noqa: E402
from live_speaker import BAND, PRESIDIUM, Recogniser, load_mps, read  # noqa: E402
import live_chat  # noqa: E402
import live_plan  # noqa: E402
import live_ai  # noqa: E402
import live_board  # noqa: E402
from sejmomat.facts import spread  # noqa: E402
from sejmomat.clubs import short as club_short  # noqa: E402
from sejmomat.social import short_title, shorten  # noqa: E402

API = "https://api.sejm.gov.pl/sejm/term10"
WARSAW = ZoneInfo("Europe/Warsaw")


def get(path):
    with urllib.request.urlopen(f"{API}/{path}", timeout=60) as r:
        return json.load(r)


def get_or_none(path):
    try:
        return get(path)
    except Exception:
        return None


def ms(dt):
    return int(dt.timestamp() * 1000)


def warsaw(text):
    return datetime.fromisoformat(text).replace(tzinfo=WARSAW)


def font(bold):
    """A Noto Sans (or any sans) font file, for ffmpeg's drawtext."""
    pattern = "Noto Sans:bold" if bold else "Noto Sans"
    try:
        path = subprocess.run(["fc-match", "-f", "%{file}", pattern], capture_output=True, text=True).stdout.strip()
        if path:
            return path
    except FileNotFoundError:
        pass
    sys.exit("No font found: install Noto Sans (or pass --font / --font-bold).")


def plenary(day):
    """The plenary stream of a day: (title, base HLS address, start, end or None)."""
    videos = get(f"videos/{day}" if day != "today" else "videos/today") or []
    v = next((v for v in videos if v.get("type") == "posiedzenie" and v.get("videoLink")), None)
    if not v:
        sys.exit("No plenary stream for that day.")
    return v["title"], v["videoLink"].split("?")[0], warsaw(v["startDateTime"]), v.get("endDateTime") and warsaw(v["endDateTime"])


def load_transcript(day):
    """[{start, end, mp}] of the MPs' spoken speeches that day (data/speeches), longer than 15 s."""
    path = ROOT / "data" / "speeches" / f"{day}.json"
    if not path.exists():
        sys.exit(f"No transcript for {day} in data/speeches.")
    out = []
    for x in json.loads(path.read_text(encoding="utf-8"))["statements"]:
        if x.get("mp") and x.get("function") == "Poseł" and not x.get("unspoken") and x.get("start") and x.get("end"):
            start, end = (datetime.fromisoformat(x[k]).replace(tzinfo=WARSAW) for k in ("start", "end"))
            if (end - start).total_seconds() >= 15:
                out.append({"start": start, "end": end, "mp": x["mp"]})
    return sorted(out, key=lambda x: x["start"])


def load_points(day):
    """[{start, end, point}] of every spoken statement that day with an agenda item (data/speeches): the
    item under way, for the cards' band in a replay, in place of the plan's guess."""
    path = ROOT / "data" / "speeches" / f"{day}.json"
    out = []
    for x in json.loads(path.read_text(encoding="utf-8"))["statements"] if path.exists() else []:
        m = re.match(r"\s*(\d+)", x.get("point") or "")
        if m and not x.get("unspoken") and x.get("start") and x.get("end"):
            start, end = (datetime.fromisoformat(x[k]).replace(tzinfo=WARSAW) for k in ("start", "end"))
            out.append({"start": start, "end": end, "point": int(m[1])})
    return sorted(out, key=lambda x: x["start"])


def clubs_on(day):
    """{MP id: club} on a day: as in that day's last vote (or the last one before it); every
    vote lists every MP under their club, absent ones too."""
    last = None
    for f in sorted((ROOT / "data" / "votings").glob("*.json"), key=lambda f: int(f.stem)):
        for v in json.loads(f.read_text(encoding="utf-8"))["votings"]:
            if v["date"][:10] <= day and (not last or v["date"] > last["date"]):
                last = v
    if not last:
        return {}
    # the first day's provisional club ids, as the site counts them (model.merge_opening_ids)
    lasting = {"PSL": "PSL-TD", "Nowa_Lewica": "Lewica", "Polska2050": "Polska2050-TD"} if last["date"][:10] == "2023-11-13" else {}
    return {mp: lasting.get(club, club) for club, b in (last.get("ballots") or {}).items() for ids in b.values() for mp in ids}


# the day's broadcast made this long before the sitting (--wait to the platform, with the YouTube
# login): listed as upcoming on the channel, found in search and open to reminders before it starts
SCHEDULE_AHEAD = timedelta(hours=12)


def stream_key():
    return os.environ.get("SEJMOMAT_RTMP", "").rstrip("/").rsplit("/", 1)[-1]


def publicize(got, n, video_start):
    """The day's broadcast ("new: <id>" / "kept: <id>" from live_chat.prepare) given its description,
    tags, category and thumbnail (live_chat.publicize; the thumbnail drawn by Overlay.thumbnail)."""
    if not got or ": " not in got:
        return
    video, day = got.split(": ", 1)[1], video_start.date()
    suffix = sitting_day(n, video_start)
    plan = [x[1] for x in live_chat.day_plan(n, day) if not live_chat.ROUTINE.match(x[1])]
    # a vote of no confidence or the like first: what most come for
    plan.sort(key=lambda t: not re.match(r"(Wotum|Zgoda|Wniosek)", t))
    topics = [f"Ustawa {t}" if t.startswith("o ") else t for t in plan]
    jpeg = None
    try:
        import io
        ov = Overlay(font(True), font(False), None, "")
        when = f"{day.day} {live_chat.MONTHS[day.month - 1]} {day.year} · od {video_start:%H:%M}"
        buf = io.BytesIO()
        ov.thumbnail(ROOT / "static" / "logo-white.png", f"{n}. posiedzenie{suffix}", when, topics).save(buf, "JPEG", quality=88)
        jpeg = buf.getvalue()
    except Exception as e:
        print(f"miniatura: nie narysowano ({e})", file=sys.stderr, flush=True)
    try:
        failed = live_chat.publicize(video, n, day, suffix, jpeg)
        print(f"opis transmisji: {'ustawiony' if not failed else failed}", flush=True)
    except Exception as e:
        print(f"opis transmisji: nie ustawiono ({e})", file=sys.stderr, flush=True)


def schedule_ahead(v, done):
    """The day's broadcast made SCHEDULE_AHEAD before the sitting (see there), once a day (`done`:
    the days already made); scheduled for when the stream goes on air (HOLDING before the start)."""
    start = warsaw(v["startDateTime"])
    if start.date() in done or datetime.now(WARSAW) < start - SCHEDULE_AHEAD:
        return
    n = sitting_number(v["title"])
    try:
        got = live_chat.schedule(n, stream_key(), start - timedelta(minutes=HOLDING), sitting_day(n, start))
    except Exception as e:
        why = live_chat._reason(e) if isinstance(e, urllib.error.HTTPError) else e
        print(f"transmisja z wyprzedzeniem: nie przygotowano ({why})", file=sys.stderr, flush=True)
        return
    print(f"transmisja z wyprzedzeniem: {got}", flush=True)
    if got == "on air":   # yesterday's still on air: tried again on the next look
        return
    done.add(start.date())
    publicize(got, n, start)


def wait_for_plenary(delay, early=0):
    """Unattended (--wait): today's plenary stream once it has been on for `delay` seconds (or
    `early` seconds before it starts, for the holding screen), checking every few minutes until
    then; on a day without one, or once it has ended, it waits for the next day's."""
    scheduled = set()
    while True:
        videos = get_or_none("videos/today") or []
        v = next((v for v in videos if v.get("type") == "posiedzenie" and v.get("videoLink")), None)
        now = datetime.now(WARSAW)
        if v and early and live_chat.configured():
            schedule_ahead(v, scheduled)
        if v:
            start, end = warsaw(v["startDateTime"]), v.get("endDateTime") and warsaw(v["endDateTime"])
            if not (end and end < now):
                ready = start + timedelta(seconds=-early if early else delay)
                if ready <= now:
                    return v["title"], v["videoLink"].split("?")[0], start, end
                print(f"{now:%H:%M} {v['title']}: starts {start:%H:%M}", flush=True)
                time.sleep(min(300, max(10, (ready - now).total_seconds())))
                continue
        time.sleep(300)



def load_gov_parties():
    """{name: party} for the government's people from outside the Sejm whose party is known
    (data/gov_parties.json, kept by hand with a source for each): the club their party sits in (PSL ->
    PSL-TD, Nowa Lewica -> Lewica, Zieloni -> KO), as the bar shows MPs."""
    try:
        data = json.loads((ROOT / "data" / "gov_parties.json").read_text(encoding="utf-8"))
        return {name: x.get("club") or x["party"] for name, x in data.items() if x.get("party")}
    except Exception:
        return {}


def sitting_day(n, when):
    """", dzień 2" for the day of a sitting of several days that `when` falls on (by the sitting's
    dates in data/proceedings.json; a day running past midnight counts with the one it began),
    else ""."""
    try:
        data = json.loads((ROOT / "data" / "proceedings.json").read_text(encoding="utf-8"))
        items = data if isinstance(data, list) else data.get("proceedings", data)
        items = items if isinstance(items, list) else list(items.values())
        dates = next((p.get("dates") or [] for p in items if isinstance(p, dict) and str(p.get("number")) == str(n)), [])
    except Exception:
        return ""
    day = when.date().isoformat()
    return f", dzień {dates.index(day) + 1}" if len(dates) > 1 and day in dates else ""


def day_over(base, video_start):
    """Whether the Sejm's video of the day (by its address) has ended: its end time set and past.
    Looked up by the day it began, as a sitting runs past midnight."""
    try:
        videos = get_or_none(f"videos/{video_start.date().isoformat()}") or []
    except Exception:
        return False
    v = next((v for v in videos if (v.get("videoLink") or "").split("?")[0] == base), None)
    end = v and v.get("endDateTime") and warsaw(v["endDateTime"])
    return bool(end and end <= datetime.now(WARSAW))

# The Sejm's video CDN sends viewers to an edge server; some of its edges sit inside
# Polish home providers' networks (Vectra's tvo-18-*) and do not answer servers in a
# data centre. If the edge given does not answer, the same path is asked of these.
FALLBACK_EDGES = ("tvo-1-1.e.blueonline.tv",)
# The CDN answers only Polish addresses: a server elsewhere fetches the video through
# an HTTP proxy in Poland (tools/vps/proxy-setup.sh), e.g. http://203.0.113.5:8888
VIDEO_PROXY = os.environ.get("SEJMOMAT_VIDEO_PROXY", "").strip()
# Telling the site we are on air (server/youtube-live.php), as YouTube will not tell it: every
# LIVE_EVERY seconds while streaming to the platform, with the key from /etc/sejmomat-live.env
LIVE_PING = os.environ.get("SEJMOMAT_LIVE_PING", "https://sejmomat.pl/srv/youtube-live.php").strip()
LIVE_KEY = os.environ.get("SEJMOMAT_LIVE_KEY", "").strip()
LIVE_EVERY = 30


def announce(live, title):
    """One report to the site: on air (with the title) or not. True if it was taken."""
    req = urllib.request.Request(LIVE_PING, data=json.dumps({"live": live, "title": title}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Sejmomat-Key": LIVE_KEY,
                                          "User-Agent": "sejmomat-live"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status == 200


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch_playlist(url):
    """(final address, text) of a playlist, following the CDN's redirects one by one so
    that an edge that does not answer can be swapped for one that does."""
    proxy = [urllib.request.ProxyHandler({"http": VIDEO_PROXY, "https": VIDEO_PROXY})] if VIDEO_PROXY else []
    opener = urllib.request.build_opener(_NoRedirect, *proxy)
    for _ in range(6):
        host = urllib.parse.urlsplit(url).hostname or ""
        edge = host.endswith(".e.blueonline.tv") and host != "r.e.blueonline.tv"
        tries = [url] + ([urllib.parse.urlsplit(url)._replace(netloc=h).geturl() for h in FALLBACK_EDGES if h != host] if edge else [])
        for i, u in enumerate(tries):
            try:
                with opener.open(u, timeout=8 if edge and i < len(tries) - 1 else 60) as r:
                    if i:
                        print(f"video edge {host} does not answer; using {urllib.parse.urlsplit(u).hostname}", file=sys.stderr)
                    return r.geturl(), r.read().decode()
            except urllib.error.HTTPError as e:
                if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                    url = urllib.parse.urljoin(u, e.headers["Location"])
                    break
                raise
            except (urllib.error.URLError, TimeoutError, OSError):
                if i == len(tries) - 1:
                    raise
    raise RuntimeError(f"too many redirects: {url}")


def source(base, start, end, quality):
    """The playlist to read from `start`. The server keeps two stores: a recent one (about
    two days, asked with "start" alone; also the live day) and the archive (asked with
    "start" and "stop"; a day is there some time after it ends). An older day asked with
    "start" alone gets a placeholder picture, so a finished day is asked of the archive
    first, and kept if its playlist covers the time asked for."""
    if end and end < datetime.now(WARSAW):
        try:
            url = variant(f"{base}?start={ms(start)}&stop={ms(end)}", quality)
            text = fetch_playlist(url)[1]
            covered = sum(float(x) for x in re.findall(r"#EXTINF:([\d.]+)", text))
            if covered >= (end - start).total_seconds() - 600:
                return url
        except Exception as e:
            print(f"archive: {e}", file=sys.stderr)
    return variant(f"{base}?start={ms(start)}", quality)


def variant(url, quality):
    """The address of one quality of the stream: the largest picture no taller than
    `quality`, else the smallest. (Live playlists list 1080p, 720p and 384p, archived
    ones 720p to 360p; the best is more than a 720p picture needs and heavy on slow links.)"""
    final, text = fetch_playlist(url)
    base, lines = final.rsplit("/", 1)[0], text.splitlines()
    found = []
    for i, line in enumerate(lines):
        m = re.search(r"RESOLUTION=\d+x(\d+)", line)
        if line.startswith("#EXT-X-STREAM-INF") and m and i + 1 < len(lines):
            found.append((int(m[1]), lines[i + 1].strip()))
    if not found:
        return final
    fit = [f for f in found if f[0] <= quality]
    height, path = max(fit) if fit else min(found)
    return path if path.startswith("http") else f"{base}/{path}"


def districts():
    """{MP id: "Okręg nr 5 (Toruń)"}: the constituency each MP was elected in (data/mps.json)."""
    path = ROOT / "data" / "mps.json"
    rows = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    return {m["id"]: f"Okręg nr {m['districtNum']} ({m['districtName']})" for m in rows
            if m.get("districtNum") and m.get("districtName")}


def fold_name(text):
    """A name to compare: lower case, no diacritics ("Kosiniak-Kamysz" stays one word)."""
    t = unicodedata.normalize("NFD", text.lower().replace("ł", "l"))
    return "".join(c for c in t if not unicodedata.combining(c))


def sitting_number(title):
    m = re.match(r"\s*(\d+)\.", title)
    return int(m[1]) if m else None


def load_tags():
    path = ROOT / "data" / "tags.json"
    return json.loads(path.read_text(encoding="utf-8")).get("bills", {}) if path.exists() else {}


def passed(v):
    return v["yes"] > v["no"] if v.get("majorityType") == "SIMPLE_MAJORITY" else v["yes"] >= (v.get("majorityVotes") or 0)


# Procedural votes under a name that says what they do (the Sejm's own is the motion's legal
# wording: "wniosek o skrócenie terminu, o którym mowa w art. 44 ust. 3 regulaminu Sejmu")
SHORT_TOPICS = [
    (r"skrócenie terminu", "przyśpieszenie ustawy"),
    (r"^wniosek o przerwę", "przerwa w obradach"),
    (r"odrzucenie projektu w pierwszym czytaniu", "odrzucenie projektu w I czytaniu"),
    (r"odrzucenie w całości projektu", "odrzucenie projektu w całości"),
    (r"odroczenie posiedzenia", "odroczenie posiedzenia"),
    (r"zamknięcie posiedzenia", "zamknięcie posiedzenia"),
    (r"kworum", "sprawdzenie kworum"),
    (r"(niezwłoczne )?przystąpienie do drugiego czytania", "od razu do II czytania, bez komisji"),
    (r"przystąpienie do trzeciego czytania", "od razu do III czytania, bez komisji"),
    (r"przystąpienie do głosowania bez kierowania", "głosowanie od razu, bez komisji"),
    (r"art\. 39 ust\. 3", "bez odsyłania do komisji"),
    (r"uzupełnienie porządku dziennego", "nowy punkt w porządku obrad"),
    (r"zmian\w* porządku dziennego", "zmiana porządku obrad"),
    (r"dodatkowe skierowanie projektu", "projekt także do innej komisji"),
    (r"odesłanie .*do komisji", "projekt z powrotem do komisji"),
    (r"reasumpcj", "powtórzenie głosowania"),
    (r"odrzucenie informacji", "odrzucenie informacji"),
]


# the chair's club, short, for the bar's strip
CHAIR_CLUB = {"Konfederacja": "Konf.", "Konfederacja_KP": "Konf. KP", "Polska2050": "Polska 2050", "RozwojPlus": "Rozwój Plus"}


def short_topic(topic):
    """A procedural vote's plain name, or the topic as it is."""
    for pattern, short in SHORT_TOPICS:
        if re.search(pattern, topic or "", re.I):
            return short
    return (topic or "").rstrip(".")


SUB_CHARS = 112   # about what a scene's subtitle line holds (18 px, the panel's width)


def vote_topic(v):
    """What a vote was on, for the scenes' subtitle: "poprawka 3 · ustawa o X", the
    procedural ones by their plain name; the bill after it unless the topic is the bill."""
    topic = short_topic(re.sub(r"^\s*Pkt\.?\s*\d+\.?\s*", "", v.get("topic") or v.get("title") or ""))
    # only an item that is a bill (a sitting's own votes, a break or the agenda, have the sitting as their item)
    bill = live_chat.item(v) if re.search(r"projek|ustaw|uchwał", v.get("title") or "", re.I) else ""
    return f"{topic} · {bill}" if bill and bill.lower() != topic.lower() else topic


def captions(shown, tags, title):
    """(item lines, topic line, vote line) for the latest vote the picture has reached."""
    if not shown:
        return f"{title}", " ", "Głosowania pojawią się tutaj, gdy zaczną się na sali."
    v = shown[-1]
    # the vote's own title names its item ("Pkt. 2 Sprawozdanie … (druki nr 611, 3202 i 3202-A)");
    # the published agenda is the planned one, in lists each numbered from 1, and the
    # items are renumbered at the sitting, so its numbers cannot be trusted
    m = re.match(r"\s*Pkt\.?\s*(\d+)", v.get("title") or "")
    n = m[1] if m else None
    text = re.sub(r"^\s*Pkt\.?\s*\d+\.?\s*", "", v.get("title") or "")
    text = re.sub(r"\s*-\s*(pierwsze|drugie|trzecie) czytanie\s*$", "", text)
    prints = [p for m in re.finditer(r"druk(?:i|ów)?\s+nr\s+([\d\-A-Za-z ,i]+)", text)
              for p in re.findall(r"\d+(?:-[A-Za-z0-9]+)?", m[1])]
    topic = next((", ".join(tags[p]) for p in prints if p in tags), "")
    head = f"Punkt {n} · {text}" if n else text
    lines = [textwrap.shorten(head, 220, placeholder="…")]   # the caption box fits it to two lines
    if not (v.get("yes") or v.get("no") or v.get("abstain")):
        # a quorum check ("Głosowanie kworum"): MPs only register as present, nothing
        # passes or fails, so no result (it used to read "ODRZUCONO: 0 za / 0 przeciw")
        present = v.get("present") or v.get("totalVoted")
        vote = f"Głosowanie nr {v['votingNumber']} · sprawdzenie kworum" + (f": obecnych {present} posłów" if present else "")
    else:
        result = "PRZYJĘTO" if passed(v) else "ODRZUCONO"
        by = proposed_by(v)   # an amendment's or minority motion's proposers: "Zgłoszona przez: KO"
        vote = (f"Głosowanie nr {v['votingNumber']} · {short_topic(v.get('topic'))}" + (f" ({by})" if by else "")
                + f" · {result}: {v['yes']} za / {v['no']} przeciw / {v['abstain']} wstrz.")
        if senate_amendment(v):   # the Sejm votes on rejecting a Senate amendment: "za" rejects it
            vote += " · poprawka Senatu " + ("odrzucona" if passed(v) else "przyjęta")
    return "\n".join(lines), (f"Temat: {topic}" if topic else " "), vote   # a line too long scrolls (live_overlay)



# where a new article, paragraph or numbered point begins inside an amendment's text: "Art. 5a.",
# "„Art. 5b.", "§ 2.", a paragraph "2. Treść", a point "2) ", "2a) ", "Rozdział 2a" (after a space, so
# "art. 5" mid-sentence and "lit. a)" stay)
UNIT_BREAK = re.compile(r"(?<!§)(?<!ust\.)(?<!art\.)(?<!Art\.)(?<!pkt)\s+(?=„?(?:Rozdział\s+\d+[a-z]*\b|Art\.\s*\d+[a-z]*\.(?:\s|$)|§\s*\d+[a-z]*\.\s|\d+[a-z]?\)\s"
                        r"|\d+[a-z]?\.\s+[A-ZĄĆĘŁŃÓŚŹŻ]))")


def split_units(text):
    """An amendment's text cut where articles, paragraphs and points begin; an article's heading
    ("Art. 11a.") stays with its first paragraph."""
    out = []
    for part in (p.strip() for p in UNIT_BREAK.split(text)):
        if not part:
            continue
        if out and re.fullmatch(r"„?(?:Art\.\s*\d+[a-z]*\.|Rozdział\s+\d+[a-z]*)", out[-1]):
            out[-1] = f"{out[-1]} {part}"
        else:
            out.append(part)
    return out


def senate_amendment(v):
    """A vote on one of the Senate's amendments (its title names the Senate's resolution, its topic
    "poprawka N"): the Sejm votes on rejecting it, so a motion passed is the amendment rejected."""
    return bool(live_chat.SENATE_RE.search(v.get("title") or "")) and (v.get("topic") or "").lower().startswith("poprawk")

DIFF_LINES = 12                                         # lines of the panel with what an amendment changes
DIFF_SLOTS = DIFF_LINES + 4                             # with PAGE_STRETCH below: lines the panel can hold
PAGE_SECONDS = 8                                        # a longer change is shown in pages, in turn, at most this long each…
PAGE_CYCLE = 30                                         # …and faster when there are many, so all pass while the next vote is
PAGE_MIN = 5                                            # called and held (about half a minute), but no faster than this
MAX_PAGES = 6
PAGE_STRETCH = 4                                        # a page may run this many lines over to keep a passage whole
RESULT_SECONDS = 12                                     # after each vote: its result full screen, seat by seat and club by club
REACTION = 8                                            # after a vote on a whole bill: the hall's reaction, the result small, before the next amendment
SHRINK = 0.5                                            # …in its last seconds (no amendment after it) it shrinks into a small window, bottom right
FULL_WIDTH, FULL_LINES = 84, 10                         # then what an amendment changes, full screen: characters a line, lines a page
PLAN_LINK_EVERY = 900                                   # seconds between chat messages with the planned item's page
PLAN_INFO_EVERY = 180                                   # under a speaker the bar names the planned item; once in this many seconds…
PLAN_INFO_FOR = 20                                      # …for this long it says instead that it is the plan, and the delay
PLAN_EVERY = 600                                        # seconds between reloads of the planned timetable (it changes during a sitting)
QUIET = 300                                             # seconds without a vote: the panel shows fun facts
# A break in the sitting: the broadcast holds its wide shot of the hall (tools/break/*.png,
# thumbnails of it), with nobody named and no votes. Then the screen shows comparisons
# (sejmomat/facts.py, "compare"), one after another, until the picture changes.
BREAK_REFS = sorted((Path(__file__).resolve().parent / "break").glob("*.png"))
BREAK_MATCH = 18                                        # a thumbnail this close to a reference (mean difference, 0-255) is the wide shot
BREAK_AFTER = 60                                        # the wide shot held this long: a break
BREAK_ENDS = 2                                          # this many snapshots in a row of something else end it
BREAK_NO_VOTE = 120                                     # …and none within this long of a vote (results are read out over wide shots too)
BREAK_NO_SPEAKER = 180                                  # …or of a speaker being named: a motion from the floor can be on the wide shot
CMP_SECONDS = 20                                        # each comparison on screen this long
THUMB = (64, 36)
SPEAKER_SECONDS = 20                                    # how long a speaker who has just begun is introduced (the card widened)
INTRO_ANIM = 0.5                                        # seconds to widen and to fold back
INTRO_STEPS = 12                                        # widths in between (each drawn once and kept)
PATH_SECONDS = 12                                       # after it, a club changer's path (Ścieżka klubowa) this long
PATH_URL = "https://sejmomat.pl/api/v1/mps/{}.json"     # an MP's club history, when there is no local build
STATE = Path.home() / ".cache" / "sejmomat-live.json"   # the speaker and chair, for a quick restart
RUN_FILE = Path.home() / ".cache" / "sejmomat-live-run.json"   # when the stream last stopped for a restart
RESTART_NOTICE = "Restart serwera transmisji: wracamy za chwilę, możliwe kilka sekund przerwy."
BACK_NOTICE = "Wracamy! Transmisja wznowiona po restarcie serwera."
RESTART_BANNER = 5                                      # seconds the picture shows the restart before it stops
RESTORE_WITHIN = 600                                    # seconds: a restart this soon after the last save names them again
SPEAKER_BAR = 600                                       # how long the bar names a speaker (until the next one)
CAPTION_LAG = 8                                         # the broadcast names a speaker this long after they begin, or later (10th percentile of 73 speeches, October 2026: median 12 s; tools/caption_lag.py)
TRANSCRIPT_GAP = timedelta(minutes=3)                   # a replay with --transcript: the item of the last statement holds this long after it
LOOKAHEAD = 25                                          # the captions are read this far ahead of the picture, so a speaker's card can start when they do
SNAP_EVERY = 1                                          # a snapshot of the caption band every this many seconds (a name may be up for little more than a second)
# the agenda board in the hall (Camera 4 of the broadcast, tools/live_board.py): the item under way, who
# has the floor and who comes next; its encoder in the video's address (ENC01 the programme), "off": none
BOARD_ENC = os.environ.get("SEJMOMAT_BOARD_ENC", "").strip() or "ENC32"
BOARD_FRESH = 30                                        # a board read this many seconds before the picture or less still counts
LINEUP_EVERY = 90                                       # under a speaker, the lineup (who comes next) unfolds once in this many seconds…
LINEUP_FOR = 12                                         # …for this long, and as long again when the next one changes (a new speaker)
LINEUP_PHASE = 45                                       # its turn kept apart from the plan's word in the bar (PLAN_INFO_*)
LINEUP_ANIM = 0.5                                       # seconds to unfold or fold
LINEUP_ROWS = 4
READ_CATCHUP = os.environ.get("SEJMOMAT_READ_CATCHUP", "").strip() or "2"   # ffmpeg -readrate_catchup for the video (see ffmpeg_command)
CLOCK_EVERY = 10                                        # the board's clock read this often (s); between, counted on from the last reading
LIST_SAMPLES = 6                                        # the end of a list of speakers: the median of this many latest speeches…
LIST_DEFAULT = {"questions": 60, "speeches": 300}       # …or, before two are timed, the clock's time at the start, else these seconds
FACT_SECONDS = 12                                       # a fact card is on screen this long…
FACT_EVERY = 60                                         # …once in this many seconds, so a long day does not run through them
CLUB_AFTER = 40                                         # a speech this far in: the cards are the speaker's club's Top 5s
TOP_SECONDS = 16                                        # a Top 5 card, longer to read
FACTS_URL = "https://sejmomat.pl/api/v1/ciekawostki.json"
PROMO_EVERY = 8                                         # one card in this many (of the general turn) is about the site
BILL_CARD_EVERY = 5                                     # …and one in this many points to the bill debated (by the plan)
AI_CARD_EVERY = 150                                     # a debate on a bill with an AI summary (tools/live_ai.py): its card at most once in this long…
AI_SECONDS = 20                                         # …on screen this long (several lines to read)
AI_BADGE = (122, 84, 196)                               # the full screen's "STRESZCZENIE AI" badge
AI_CYCLE = 24                                           # before a bill's first vote in a run and its vote on the whole: the summary full screen, at most this long
LEAGUE_CARD_EVERY = 8                                   # …and one in this many shows the fantasy game's leaders
LEAGUE_URL = "https://sejmomat.pl/srv/fantasy.php?a=leaders"   # the game's ranking (server/fantasy.php)
LEAGUE_EVERY = 600                                      # seconds between looks at it
LEAGUE_POSITIONS = ["Mówcy", "Buntownicy", "Lojaliści", "Klikacze", "Zwycięzca", "Opozycjonista"]   # game.json's positions, as a heading
LEAGUE_DATA = "https://sejmomat.pl/api/v1/fantasy/"     # the game's data (sejmomat/fantasy.py): who scored what
MP_STATS_EVERY = 1800                                   # the league's best MPs: at most once in this long, as a card and in a break
PROMOS = [
    {"kind": "promo", "title": "Zagraj w Sejmdle", "headline": "Codzienne gry o Sejmie",
     "text": "Zgadnij posła, uzupełnij słowo z mównicy, rozpoznaj jak najwięcej twarzy w minutę.",
     "url": "sejmomat.pl/sejmdle"},
    {"kind": "promo", "title": "Wesprzyj Sejmomat", "headline": "Sejmomat jest darmowy i niezależny",
     "text": "Jeśli Ci się przydaje, możesz postawić twórcy kawę.",
     "url": "buycoffee.to/sejmomat"},
]


def load_facts():
    """The site's fun facts (sejmomat/facts.py): from a local build if there is one, else the site."""
    local = ROOT / "site" / "api" / "v1" / "ciekawostki.json"
    try:
        if local.exists():
            found = json.loads(local.read_text(encoding="utf-8"))
        else:
            with urllib.request.urlopen(FACTS_URL, timeout=30) as r:
                found = json.load(r)
    except Exception:
        return []
    # the site's first version had plain sentences
    return [f if isinstance(f, dict) else {"kind": "fact", "title": "Czy wiesz, że…", "value": "", "unit": "", "text": f}
            for f in found]
_diffs = {}


def _plain(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html)).strip()


# an amendment's authors as the report names them, shortened for the screen
AUTHOR_CLUB = {"Konfederacja Wolność i Niepodległość": "Konfederacja", "Konfederacja Korony Polskiej": "KKP",
               "PSL Trzecia Droga": "PSL", "PSL–TD": "PSL", "PSL-TD": "PSL", "Polska 2050": "Polska 2050",
               "Koalicja Obywatelska": "KO", "Prawo i Sprawiedliwość": "PiS", "Rozwój Plus": "Rozwój+"}
_mp_clubs = {}


def _mp_club(name):
    """The club of "poseł J. Kowalski" (initial and surname), or None when not one MP."""
    if not _mp_clubs:
        for m in load_mps(ROOT):
            if m.get("active"):
                parts = m["name"].split()
                _mp_clubs.setdefault((parts[0][0], parts[-1]), []).append(m.get("club") or "niez.")
    m = re.match(r"(?:poseł|posłanka)\s+(\w)\.\s*(?:\w\.\s*)?([\w-]+)$", name.strip())
    clubs = _mp_clubs.get((m[1], m[2])) if m else None
    return clubs[0] if clubs and len(clubs) == 1 else None


def proposer(a):
    """Who proposed an amendment and what the committee advises: "zgłasza: PiS · komisja: odrzucić",
    "zgłasza: poseł J. Kowalski (PiS)", "zgłasza: Senat"; None when not known."""
    it = a.get("item") or {}
    names = []
    for x in it.get("authors") or []:
        x = x.strip()
        if x.startswith("KP "):
            club = x[3:].strip()
            names.append(AUTHOR_CLUB.get(club, club))
        else:
            club = _mp_club(x)
            names.append(f"{x} ({AUTHOR_CLUB.get(club, club_short(club))})" if club and club != "niez." else x)
    names = list(dict.fromkeys(names))   # a club named twice ("KP KO", "KP KO")
    if not names and a.get("kind") == "senate":
        names = ["Senat"]
    if not names:
        return None
    who = "zgłasza: " + ", ".join(names[:3]) + (f" i {len(names) - 3} innych" if len(names) > 3 else "")
    rec = (it.get("recommendation") or "").strip()
    return f"{who} · komisja: {rec}" if rec else who


def proposed_by(v):
    """For a vote on an amendment or a minority motion: "Zgłoszona przez: KO, Lewica" ("Zgłoszony" a
    minority motion, "Zgłoszone" several), from its panel's lookup (cached); else None."""
    topic = (v.get("topic") or "").lower()
    if not topic.startswith(("poprawk", "wniosek mniejszości", "wnioski mniejszości")):
        return None
    # any panel of this vote already worked out will do (the amendment's own screen asks for one ahead of
    # the vote, at its own width); else this one is asked for, in the background
    who = next((got[1][3] for key, got in list(_diffs.items()) if key[:2] == (v["sitting"], v["votingNumber"]) and got[1][3]), None)
    who = who or diff_panel(v)[3]
    if not who:
        return None
    names = who.split(" · komisja")[0].removeprefix("zgłasza: ")
    form = "Zgłoszone" if topic.startswith(("poprawki", "wnioski")) else "Zgłoszony" if topic.startswith("wniosek") else "Zgłoszona"
    return f"{form} przez: {names}"


# an amendment's panel is worked out off the drawing loop: the first of a bill's amendments reads and links
# its whole report, which for the 2027 budget took 5 s here and 22 s on the stream's server, and the
# picture froze for as long (4 December 2026). Until it is ready the panel is empty (no amendment screen
# yet); the stream asks ahead of each vote, so it is usually there in time. --fast renders wait for it.
_diff_pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
_diff_pending = set()
DIFF_WAIT = False


def diff_panel(v, width=46, lines=None):
    """diff_panel_now's answer if it is ready, else ("", [], None, None) while it is worked out in the background."""
    key = (v["sitting"], v["votingNumber"], width, lines)
    if DIFF_WAIT or (key in _diffs and (_diffs[key][1][1] or time.time() - _diffs[key][0] < 60)):
        return diff_panel_now(v, width, lines)
    if key not in _diff_pending:
        _diff_pending.add(key)

        def work():
            try:
                diff_panel_now(v, width, lines)
            except Exception as e:
                print(f"poprawka {v.get('votingNumber')}: {e}", file=sys.stderr, flush=True)
            finally:
                _diff_pending.discard(key)
        _diff_pool.submit(work)
    return ("", [], None, None)


def diff_panel_now(v, width=46, lines=None):
    """(heading, [page of (colour, line)], print number, who proposed it and the committee's advice)
    for a vote on amendments or minority
    motions: what the first of them changes in the bill (removed lines red, added green), or
    its text, in pages of DIFF_LINES - 1 lines; ("", [], None) otherwise. The print holds
    them all (sejmomat.pl/<print> opens its page). Needs the report prints in data/prints
    (git pull)."""
    key = (v["sitting"], v["votingNumber"], width, lines)
    if key in _diffs and (_diffs[key][1][1] or time.time() - _diffs[key][0] < 60):
        return _diffs[key][1]
    if key in _diffs:
        # tried before, without the print: forget what the site's code remembers of missing prints
        for f in vars(model).values():
            if hasattr(f, "cache_clear"):
                f.cache_clear()
    out = ("", [], None, None)
    try:
        linked = [a for a in link_amendments({**v, "prints": None}) if a["item"]]
    except Exception:
        linked = []
    if linked:
        a = linked[0]
        it = a["item"]
        what = {"minority": "wniosek mniejszości", "amendment": "poprawka", "senate": "poprawka Senatu"}[a["kind"]]
        passages = []   # each a list of (colour, line), kept on one page where it fits

        def wrap(text, mark, colour):
            # each article, paragraph and numbered point on a line of its own (an amendment adding
            # art. 5a and 5b reads as two blocks, not one run of text)
            parts = split_units(text) or [""]
            out = []
            for k, part in enumerate(parts):
                lead = f"{mark} " if k == 0 else "  "
                out += [(colour, line) for line in textwrap.wrap(lead + part, width, subsequent_indent="   ") or [mark]]
            return out
        changes = (it.get("bill_diff") or {}).get("changes") or []
        for ch in changes:
            where = [("w", line) for line in textwrap.wrap(ch.get("where") or "", width)]
            for r in ch.get("rows", []):
                html = r["html"]
                if r["state"] == "removed":
                    passages.append(wrap(_plain(html), "–", "r"))
                elif r["state"] == "added":
                    passages.append(wrap(_plain(html), "+", "g"))
                elif r["state"] == "changed":
                    passages.append(wrap(_plain(re.sub(r"<ins>.*?</ins>", "", html)), "–", "r")
                                    + wrap(_plain(re.sub(r"<del>.*?</del>", "", html)), "+", "g"))
                else:
                    continue
                if where:   # the place in the bill goes with its first passage
                    passages[-1] = where + passages[-1]
                    where = []
        if not passages:
            # no comparison with the bill: the amendment's own words, an article or point a block
            passages = [[("w", line)] for part in split_units(_plain(it.get("text") or ""))
                        for line in textwrap.wrap(part, width)]
        who = proposer(a)
        per = (lines or DIFF_LINES) - 1 - (1 if who else 0)   # a line for who proposed it, on every page
        pages, page = [], []
        for passage in passages:
            # a passage that fits on a page (stretched a little) is not split across pages
            if page and len(page) + len(passage) > per + PAGE_STRETCH and len(passage) <= per + PAGE_STRETCH:
                pages.append(page)
                page = []
            for row in passage:
                if len(page) >= per + PAGE_STRETCH:
                    pages.append(page)
                    page = []
                page.append(row)
            if len(page) >= per:
                pages.append(page)
                page = []
        if page:
            # a short last page joins the one before when they fit together
            if pages and len(page) <= 3 and len(pages[-1]) + len(page) <= per + PAGE_STRETCH:
                pages[-1] += page
            else:
                pages.append(page)
        if len(pages) > MAX_PAGES:
            pages = pages[:MAX_PAGES]
            pages[-1] = pages[-1][:per - 1] + [("w", f"… dalej w druku nr {a['source']}")]
        if who:
            pages = [[("y", textwrap.shorten(who[0].upper() + who[1:], width, placeholder="…"))] + p for p in pages]
        out = (f"Co zmienia {what} {a['number']}" + (f" (druk {a['source']})" if a["source"] else ""), pages, a["source"], who)
    # nothing found is tried again a minute later: the report print may not be pulled yet
    _diffs[key] = (time.time(), out)
    return out


FPS = 25
# minutes before the sitting's planned start the stream goes on air with a "Start o 10:00" screen
# (--wait to the platform only), until the picture reaches the start; 0: none
HOLDING = int(os.environ.get("SEJMOMAT_HOLDING", "").strip() or 10)


# the picture fitted to 1280x720
FIT = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2"


# A live playlist asked "from start" lists everything from that moment to the live edge, but
# ffmpeg plays a live playlist from 3 segments before its end unless told otherwise: the picture
# was then live while the captions waited the delay (5 November 2026). From its first segment.
FROM_START = ["-live_start_index", "0"]


def snapshot_command(ahead, snapshot):
    """A second ffmpeg, apart from the picture's (in the same process the two readings
    held each other back): the stream from LOOKAHEAD seconds further on, read at
    normal speed, its keyframes alone (one a second in the Sejm's stream, all the
    snapshots need), the caption band saved every SNAP_EVERY seconds as numbered files."""
    proxy = ["-http_proxy", VIDEO_PROXY] if VIDEO_PROXY else []
    bx, by, bw, bh = BAND
    # and, numbered alike, a tiny grey thumbnail of the whole picture, to tell a break by
    thumbs = str(snapshot).replace("band-", "thumb-")
    graph = (f"[0:v]fps=1/{SNAP_EVERY},split=2[a][b];[a]{FIT},crop={bw}:{bh}:{bx}:{by}[band];"
             f"[b]scale={THUMB[0]}:{THUMB[1]},format=gray[thumb]")
    return ["ffmpeg", "-hide_banner", "-loglevel", "error", "-re", *proxy, *FROM_START, "-skip_frame", "nokey", "-i", ahead, "-an",
            "-filter_complex", graph,
            "-map", "[band]", "-f", "image2", "-start_number", "0", "-y", str(snapshot),
            "-map", "[thumb]", "-f", "image2", "-start_number", "0", "-y", thumbs]


def board_command(src, pattern):
    """A third ffmpeg, for the agenda board (tools/live_board.py): its smallest picture, keyframes
    alone, one frame saved every BOARD_EVERY seconds as numbered files. No audio, no scaling: the
    cheapest reading there is (the server encodes the stream on all its cores)."""
    proxy = ["-http_proxy", VIDEO_PROXY] if VIDEO_PROXY else []
    return ["nice", "-n", "10", "ffmpeg", "-hide_banner", "-loglevel", "error", "-re", *proxy, *FROM_START, "-skip_frame", "nokey",
            "-i", src, "-an", "-vf", f"fps=1/{live_board.BOARD_EVERY}", "-f", "image2", "-start_number", "0", "-y", str(pattern)]


def people(n):
    """"1 osoba", "3 osoby", "5 osób"."""
    word = "osoba" if n == 1 else "osoby" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else "osób"
    return f"{n} {word}"


# x264's speed for a stream (SEJMOMAT_PRESET): superfast takes a third less of the CPU than
# veryfast, ultrafast two thirds, at some cost in picture at the same bitrate. The overlay is laid
# on in yuv420 after converting it once a frame (format=auto took a fifth more). Measured on 60 s
# of a sitting, 4 cores: x264 veryfast 7.9 s, superfast 5.0 s, ultrafast 2.8 s; the overlay 4.3 s.
PRESET = os.environ.get("SEJMOMAT_PRESET", "superfast").strip() or "superfast"
# where the overlay is laid on the picture: "420" (cheap: colour per 2x2 pixels, edges of coloured
# boxes a little blocky) or "444" (full colour, a little more CPU); the stream goes out in yuv420 either way
BLEND = "444" if os.environ.get("SEJMOMAT_BLEND", "").strip() == "444" else "420"
# the picture's height out: 720 (the server) or 1080 (sharper, about twice the CPU: for a strong
# computer); the overlay is drawn at 1280x720 and scaled up smoothly to 1080p
OUT_H = 1080 if os.environ.get("SEJMOMAT_HEIGHT", "").strip() == "1080" else 720
OUT_W = OUT_H * 16 // 9
# music in the breaks (tools/music, CC BY: its credit on screen while it plays); "off" for none
MUSIC = os.environ.get("SEJMOMAT_BREAK_MUSIC", "").strip() or str(ROOT / "tools" / "music" / "local-forecast-elevator.mp3")
MUSIC_CREDIT = os.environ.get("SEJMOMAT_MUSIC_CREDIT", "").strip() or \
    "Muzyka: „Local Forecast – Elevator”, Kevin MacLeod (incompetech.com) · CC BY 4.0"
MUSIC_GAIN = 0.6        # the music's volume (the hall's sound is muted in a break: measured -90 dB)
MUSIC_FADE = 3.0        # seconds to fade in and out
RATE = 44100            # the music's samples a second, two channels, 16 bit


def ffmpeg_command(src, out, snapshot, fast=False, music=None):
    """The ffmpeg command: the stream read at normal speed and scaled to 1280x720,
    with the overlay (RGBA frames from this script, on stdin) laid over it; and,
    every SNAP_EVERY seconds, the band where the broadcast names a speaker, saved
    as numbered files (`snapshot`, a pattern with %d: file n is the picture SNAP_EVERY * n
    seconds in) for the speaker recognition (tools/live_speaker.py; snapshot None: not
    needed here, as when snapshot_command reads them ahead). The picture ends when the
    overlay does (stdin closed), so a file is finished properly."""
    proxy = ["-http_proxy", VIDEO_PROXY] if VIDEO_PROXY else []
    # -re reads the video in real time; after a stall (a slow segment from the CDN, a frame that took long)
    # ffmpeg's default catch-up is 1.05x, so the stream ran further behind with every stall during the votes of
    # 4 December 2026 (60 s and growing): READ_CATCHUP times real time instead, until it is level again
    inputs = [*([] if fast else ["-re", "-readrate_catchup", READ_CATCHUP]), *proxy, *FROM_START, "-i", src,
              "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-framerate", str(FPS), "-thread_queue_size", "64", "-i", "pipe:0"]
    if music:   # the break music, from this script: a named pipe of raw samples (silence between breaks)
        inputs += ["-f", "s16le", "-ar", str(RATE), "-ac", "2", "-thread_queue_size", "16", "-i", music]
    bx, by, bw, bh = BAND
    fit = FIT if OUT_H == H else f"scale={OUT_W}:{OUT_H}:force_original_aspect_ratio=decrease,pad={OUT_W}:{OUT_H}:(ow-iw)/2:(oh-ih)/2"
    scaled = f"[0:v]{fit},fps={FPS}"
    ovl = f"[1:v]{'' if OUT_H == H else f'scale={OUT_W}:{OUT_H}:flags=lanczos,'}format=yuva{BLEND}p[ovl]"
    lay = f"[base][ovl]overlay=0:0:format=yuv{BLEND}:eof_action=endall{',format=yuv420p' if BLEND == '444' else ''}[v]"
    if snapshot:
        # the caption band is read at 1280x720, where BAND is measured
        band = f"[cap]{'' if OUT_H == H else f'scale={W}:{H},'}fps=1/{SNAP_EVERY},crop={bw}:{bh}:{bx}:{by}[band]"
        v = f"{scaled},split=2[base][cap];{ovl};{lay};{band}"
    else:
        v = f"{scaled}[base];{ovl};{lay}"
    if music:
        # amix halves each input (its "normalize" switch is only in ffmpeg 4.4 and later): doubled after
        # both from zero: the live stream's timestamps start where its day began (39,804 s on 6 November
        # 2026), the music's at 0, and amix waited for the music to catch up: the stream stalled
        v += (";[0:a]asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=stereo[hall];[2:a]asetpts=PTS-STARTPTS[mus];"
              "[hall][mus]amix=inputs=2:duration=first:dropout_transition=0,volume=2[a]")
    # on a server (no terminal) the progress line once a minute, for the log
    quiet = [] if sys.stderr.isatty() else ["-stats_period", "60"]
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "warning", *quiet, *inputs, "-filter_complex", v, "-map", "[v]",
           "-map", "[a]" if music else "0:a?"]
    rate = "6800k" if OUT_H == 1080 else "4500k"
    enc = ["-c:v", "libx264", "-preset", PRESET, "-b:v", rate, "-maxrate", rate, "-bufsize", f"{2 * int(rate[:-1])}k",
           "-pix_fmt", "yuv420p", "-g", "50", "-c:a", "aac", "-b:a", "128k", "-ar", "44100"]
    snap = ["-map", "[band]", "-f", "image2", "-start_number", "0", "-y", str(snapshot)] if snapshot else []
    if out == "preview":
        return cmd + enc + ["-f", "matroska", "-"] + snap, True
    if out == "rtmp":
        return cmd + enc + rtmp_out() + snap, False
    # a file: compressed for upload (constant quality) rather than for a live link (constant rate)
    enc = [*enc[:4], "-crf", "23", *enc[6:]]
    return cmd + enc + ["-shortest", "-y", out] + snap, False


def rtmp_out():
    """ffmpeg's output for the live link: YouTube (SEJMOMAT_RTMP), and X too when SEJMOMAT_RTMP_X is
    set (not "off"): one encode sent to both by the tee muxer. A failure or a stall on X's side is
    ignored (its own queue, see below), so YouTube goes on; one on YouTube's still ends ffmpeg, as
    before (the stream's restart handles it)."""
    url = os.environ.get("SEJMOMAT_RTMP")
    if not url:
        sys.exit("Set SEJMOMAT_RTMP to the platform's address with your stream key.")
    x = os.environ.get("SEJMOMAT_RTMP_X", "").strip()
    if not x or x == "off":
        return ["-f", "flv", url]
    esc = lambda u: u.replace("\\", "\\\\").replace("|", "\\|").replace("[", "\\[").replace("]", "\\]")
    # X behind its own queue (the fifo muxer): a server that stops reading (X did, after about a minute with
    # no broadcast running, 14 December 2026) would otherwise hold the tee, and YouTube's picture with it.
    # The queue drops X's packets when full and reconnects; YouTube never waits for X.
    # The fifo is X's own muxer (fifo_format=flv), not tee's use_fifo: Ubuntu's ffmpeg 8.0 hands use_fifo's
    # fifo_options to the flv muxer, which refuses them, and X then got nothing. At the end, closing a
    # stalled X can hold ffmpeg; the stream's shutdown (wait, terminate, kill) bounds it, YouTube closed first.
    fifo = "f=fifo:fifo_format=flv:queue_size=250:drop_pkts_on_overflow=1:attempt_recovery=1:recovery_wait_time=5"
    return ["-flags", "+global_header", "-f", "tee",
            f"[f=flv]{esc(url)}|[{fifo}:onfail=ignore]{esc(x)}"]


def holding(overlay, title, at, until, out):
    """The screen before the sitting, sent until `until`: the card (Overlay.holding) redrawn
    once a second for the minutes left, the break music under it (or silence). Its own ffmpeg,
    ended before the stream's: YouTube keeps the broadcast through the moment between the two
    (auto-stop is off)."""
    music = MUSIC if MUSIC != "off" and Path(MUSIC).exists() else None
    overlay.credit = MUSIC_CREDIT if music else None
    sound = ["-stream_loop", "-1", "-re", "-i", music] if music else \
        ["-f", "lavfi", "-i", f"anullsrc=channel_layout=stereo:sample_rate={RATE}"]
    rate = "6800k" if OUT_H == 1080 else "4500k"
    if out == "rtmp":
        dest = rtmp_out()
    else:
        dest = ["-f", "matroska", "-y", out if out != "preview" else "holding.mkv"]
    # one picture a second in, 25 out: a still screen needs no more from this script
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "warning", *([] if sys.stderr.isatty() else ["-stats_period", "60"]),
           "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-framerate", "1", "-i", "pipe:0", *sound,
           "-filter_complex", f"[0:v]scale={OUT_W}:{OUT_H}:flags=lanczos,fps={FPS},format=yuv420p[v]",
           "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-preset", PRESET, "-tune", "stillimage",
           "-b:v", "1500k", "-maxrate", rate, "-bufsize", f"{2 * int(rate[:-1])}k", "-g", "50",
           "-c:a", "aac", "-b:a", "128k", "-ar", str(RATE), "-shortest", *dest]
    print(f"ekran przed obradami: start o {at:%H:%M}, do {until:%H:%M:%S}", flush=True)
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    frame, shown, began = None, None, time.monotonic()
    try:
        i = 0
        while proc.poll() is None:
            now = datetime.now(WARSAW)
            if now >= until:
                break
            left = max(0, -(-int((at - now).total_seconds()) // 60))   # minutes, rounded up
            if left != shown:
                frame, shown = overlay.holding(title, at, left).tobytes(), left
            proc.stdin.write(frame)
            i += 1
            time.sleep(max(0, began + i - time.monotonic()))
    except BrokenPipeError:
        print("ekran przed obradami: ffmpeg przerwał", file=sys.stderr, flush=True)
    finally:
        overlay.credit = None
        try:
            proc.stdin.close()
            proc.wait(timeout=10)
        except Exception:
            proc.kill()


def speaker_stats(m):
    """The figures on a speaker's card, [label, value] (also tools/cards_pdf.py, so its preview matches)."""
    pct = lambda x: f"{(x or 0) * 100:.1f}%".replace(".", ",")   # noqa: E731
    return [["frekwencja", pct(m.get("turnout"))], ["wyłamania", pct(m.get("brokeLineRate"))],
            ["interpelacje", str(m.get("questions", 0))], ["zmiany klubu", str(m.get("clubSwitches", 0))]]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--at", help='replay from this Warsaw time, e.g. "2026-10-22 17:40"')
    # the API lists a vote 1-2 minutes after it is taken (114 s seen on 5 November 2026, votes
    # coming in batches); the picture waits long enough for the vote to be there when it gets to it
    ap.add_argument("--delay", type=int, default=150, help="live: seconds behind live (default 150)")
    ap.add_argument("--out", default="preview", help='"preview" (window), "rtmp" (SEJMOMAT_RTMP), or a file name')
    ap.add_argument("--seconds", type=int, help="stop after this many seconds")
    ap.add_argument("--quality", type=int, default=720, help="stream quality to read: picture height, e.g. 1080, 720, 384 (default 720)")
    ap.add_argument("--demo", action="store_true", help="for a demo recording: a card every 13 s, the liveliest ones first, no cards about the site")
    ap.add_argument("--no-speakers", action="store_true", help="no speaker recognition (needs tesseract with Polish)")
    ap.add_argument("--no-lookahead", action="store_true", help="read the name caption from the picture itself, not a second reading of the stream ahead of it")
    ap.add_argument("--transcript", action="store_true", help="replay: who speaks from the day's transcript (data/speeches), not the screen")
    ap.add_argument("--fast", action="store_true", help="to a file: as fast as the computer can, not in real time")
    ap.add_argument("--announce", action="store_true", help="a replay to the platform: tell the site it is on air too (live streams always do, with SEJMOMAT_LIVE_KEY set)")
    ap.add_argument("--no-chat", action="store_true", help="no vote links in the YouTube chat (tools/live_chat.py)")
    ap.add_argument("--chat", action="store_true", help="a replay to the platform: vote links in its chat too (live streams always have them)")
    ap.add_argument("--wait", action="store_true", help="live, unattended: wait for the day's sitting instead of stopping when there is none")
    ap.add_argument("--font", help="regular font file")
    ap.add_argument("--font-bold", help="bold font file")
    args = ap.parse_args()
    global DIFF_WAIT
    DIFF_WAIT = args.fast   # a --fast file render is not real time: amendment panels may be waited for
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is needed.")

    if args.at:
        start = datetime.fromisoformat(args.at).replace(tzinfo=WARSAW)
        title, base, _, end = plenary(start.date().isoformat())
        mode = "Retransmisja"
    else:
        early = HOLDING * 60 if args.wait and args.out == "rtmp" else 0
        title, base, video_start, end = wait_for_plenary(args.delay, early) if args.wait else plenary("today")
        mode = f"Na żywo, ~{round(args.delay / 60)} min opóźnienia"
    n = sitting_number(title)
    # the day's broadcast on YouTube, before the video goes: a previous day's left on air (auto-stop
    # is off) ended, then one for today waiting on the key (YouTube does not always start one)
    if args.out == "rtmp" and not args.at and live_chat.configured():
        try:
            # (the holding screen may have put the broadcast on air before the video began)
            old = live_chat.close_before(video_start - timedelta(minutes=HOLDING + 5))
            if old:
                print(f"transmisja z poprzedniego dnia zakończona: {old}", flush=True)
                time.sleep(15)   # YouTube ends it before the new one is made
            got = live_chat.prepare(n, stream_key(), video_start - timedelta(minutes=HOLDING + 5),
                                    sitting_day(n, video_start))
            print(f"transmisja na dziś: {got}" if got else "transmisja na dziś: klucza nie ma wśród strumieni kanału",
                  flush=True)
            publicize(got, n, video_start)   # again: the timetable may have changed since it was made
        except Exception as e:
            why = live_chat._reason(e) if isinstance(e, urllib.error.HTTPError) else e
            print(f"transmisja na dziś: nie przygotowano ({why})", file=sys.stderr, flush=True)
    if not args.at:
        # before the sitting: the holding screen until the picture, args.delay behind, reaches its start
        until = video_start + timedelta(seconds=args.delay)
        if early and datetime.now(WARSAW) < until:
            holding(Overlay(args.font_bold or font(True), args.font or font(False), ROOT / "static" / "logo-white.png", ""),
                    f"{title}{sitting_day(n, video_start)}", video_start, until, args.out)
        start = datetime.now(WARSAW).replace(microsecond=0) - timedelta(seconds=args.delay)
    src = source(base, start, end, args.quality)
    tags, facts = load_tags(), load_facts()
    # the general turn, and for each club its own cards (its Top 5s, its card), for while one of its MPs speaks
    by_club = {}
    for f in facts:
        if f.get("for_club") or (f.get("stats") and f.get("kind") == "fact" and f.get("club")):
            by_club.setdefault(f.get("for_club") or f["club"], []).append(f)
    for pool in by_club.values():
        pool.sort(key=lambda f: f.get("kind") != "top5")   # its Top 5s first, then the club's card
    # the comparisons, for breaks only: clubs and MPs taking turns
    # clubs from the list; MPs drawn at random each time from the pool (sejmomat/facts.py, mp_compare)
    # clubs against clubs and, in between, "Antyteza": the MPs who vote most unlike each other
    clubs_cmp = [f for f in facts if f.get("kind") == "compare" and f.get("topic") == "clubs"]
    anti = [f for f in facts if f.get("kind") == "compare" and f.get("topic") == "antyteza"]
    compares = [c for pair in zip_longest(clubs_cmp, anti) for c in pair if c]
    # the words said most in the chamber (a break's list) and each MP's word cloud (while they speak)
    word_lists = [f for f in facts if f.get("kind") == "words" and f.get("rows")]
    clouds = next((f["clouds"] for f in facts if f.get("kind") == "mp_clouds"), {})
    gov_roles = next((f["roles"] for f in facts if f.get("kind") == "mp_roles"), {})   # "Wicemin. · MON", beside the club
    # the government's people who are not MPs (deputy ministers and others, from the transcripts):
    # recognised from the caption like MPs, shown on the bar with their role (no card: no figures)
    gov_people = next((f["people"] for f in facts if f.get("kind") == "gov_people"), {})
    gov_parties = load_gov_parties()
    mp_pool = next((f["mps"] for f in facts if f.get("kind") == "mp_pool"), [])
    mp_pairs = {}   # the pair drawn for a slot, kept for that slot (and its drawing cached by the overlay)

    def mp_pair(slot):
        if slot not in mp_pairs:
            from sejmomat.facts import mp_compare
            # only MPs whose photos are in already (one fetched while drawing stalled the picture
            # for seconds); until enough are, a club comparison instead
            spoke = [m for m in mp_pool if m["speeches"] and overlay._photos.get(m["id"]) is not None]
            towns = sorted({m["num"] for m in spoke if any(x["num"] == m["num"] and x["tag"] != m["tag"] for x in spoke)})
            if not towns:
                return None
            num = random.choice(towns)
            k = random.choice([m for m in spoke if m["num"] == num and m["tag"] == "Koalicja"])
            o = random.choice([m for m in spoke if m["num"] == num and m["tag"] == "Opozycja"])
            for mp in (k["id"], o["id"]):
                overlay.photo(mp)
            if len(mp_pairs) > 20:
                mp_pairs.clear()
            mp_pairs[slot] = mp_compare(k, o)
        return mp_pairs[slot]
    # Posłowie z regionu: each MP's constituency, shown while they speak (with their club's cards)
    region_of = {mp: f for f in facts if f.get("kind") == "region" for mp in f.get("mps", [])}
    facts = [f for f in facts if not f.get("for_club") and f.get("kind") not in ("compare", "region", "mp_pool", "words", "mp_clouds", "mp_roles", "gov_people")]
    every, first, club_after, promos = FACT_EVERY, 0, CLUB_AFTER, PROMOS
    if args.demo:
        # the liveliest cards first, one after another, from the start of the recording
        kinds = {k: [f for f in facts if f.get("kind") == k] for k in ("top5", "mp", "fact")}
        club = [f for f in kinds["fact"] if f.get("stats")]
        lively = [kinds["top5"][:1], club[:1], kinds["mp"][:1], [f for f in kinds["fact"] if "bunt" in f["title"].lower()],
                  kinds["top5"][1:2], kinds["mp"][1:2]]
        picked = spread([f for group in lively for f in group if f.get("kind") != "top5"],
                        [f for group in lively for f in group if f.get("kind") == "top5"])
        facts = picked + [f for f in facts if f not in picked]
        every, first, club_after, promos = 13, start.timestamp(), SPEAKER_SECONDS, []
    print(f"{title} · from {start:%H:%M:%S} · sitting {n}")

    overlay = Overlay(args.font_bold or font(True), args.font or font(False), ROOT / "static" / "logo-white.png",
                      f"SEJMOMAT · {mode} · {title}")
    # the photos, before the first frame needs them: 8 at a time (the Sejm's API takes a
    # second or two each; afterwards they come from the cache on disk)
    mps = {mp for card in facts + [f for fs in by_club.values() for f in fs]
           for mp in [card.get("mp")] + [r["mp"] for r in card.get("rows") or []] if mp}
    began = time.monotonic()
    print(f"MP photos for the cards: {len(mps)}", flush=True)
    with ThreadPoolExecutor(8) as pool:
        for i, _ in enumerate(pool.map(overlay.photo, sorted(mps)), 1):
            if i % 20 == 0 and i < len(mps):
                print(f"  photos {i}/{len(mps)}…", flush=True)
        # those that failed (the API is slow now and then), once more
        again = [mp for mp in mps if overlay.photo(mp) is None]
        for mp in again:
            overlay._photos.pop(mp, None)
        list(pool.map(overlay.photo, again))
    got = sum(1 for mp in mps if overlay.photo(mp))
    print(f"MP photos: {got} of {len(mps)} in {time.monotonic() - began:.0f} s", flush=True)
    # the photos of every MP a break's comparison may draw, in the background (fetched while a
    # frame was being drawn, one stalled the picture for a second)
    def fetch_pool_photos():
        with ThreadPoolExecutor(4) as fetcher:
            list(fetcher.map(overlay.photo, sorted({m["id"] for m in mp_pool})))
    threading.Thread(target=fetch_pool_photos, daemon=True).start()
    votes = []
    ballots = {}   # vote number -> {MP id: "Y" | "N" | "A" | "X"}, for the break's chamber scene
    ballot_clubs = {}   # vote number -> {MP id: club}, as the vote records it
    want_ballots = set()   # votes the break would show seat by seat (a replay's latest is not the day's)
    lock = threading.Lock()
    VOTE_CODE = {"YES": "Y", "NO": "N", "ABSTAIN": "A", "ABSENT": "X"}

    def poll():
        # new votes every 20 s, in the background; the ballots MP by MP (the list has only totals)
        # of the latest votes and of those the screen asked for, once per vote, checked every second
        last, tried = 0, {}
        while True:
            if time.time() - last >= 20:
                last = time.time()
                got = get_or_none(f"votings/{n}") if n else None
                if got:
                    with lock:
                        votes[:] = sorted(got, key=lambda v: v["votingNumber"])
                    want_ballots.update(v["votingNumber"] for v in votes[-3:])
            for num in sorted(want_ballots - set(ballots)):
                if time.time() - tried.get(num, 0) < 10:   # not there yet: again in a while
                    continue
                tried[num] = time.time()
                one = get_or_none(f"votings/{n}/{num}")
                if one and one.get("votes"):
                    ballot_clubs[num] = {x["MP"]: x.get("club") or "niez." for x in one["votes"]}
                    ballots[num] = {x["MP"]: VOTE_CODE.get(x.get("vote"), "X") for x in one["votes"]}
            time.sleep(1)
    threading.Thread(target=poll, daemon=True).start()

    # who is speaking: the broadcast's name caption, read every SNAP_EVERY seconds
    work = Path(tempfile.mkdtemp(prefix="sejmomat-live-"))
    snapshot = work / "band-%d.png"
    # one who is also an MP ("Marcin Robert Kulasek" in the transcripts, the MP "Marcin Kulasek") stays
    # the MP, with the role: two entries would tie and name nobody
    mp_list_all = load_mps(ROOT)
    mp_key = {(fold_name(m["name"].split()[0]), fold_name(m["name"].split()[-1])): m for m in mp_list_all if m.get("active")}
    gov_entries = []
    for name, role in gov_people.items():
        mp = mp_key.get((fold_name(name.split()[0]), fold_name(name.split()[-1])))
        if mp:
            gov_roles.setdefault(str(mp["id"]), role)
        else:
            gov_entries.append({"id": None, "name": name, "club": gov_parties.get(name), "active": True, "gov": role})
    for m in mp_list_all:   # an MP's government role confirms a short surname ("Prezes Rady Ministrów" over TUSK)
        m["role"] = gov_roles.get(str(m["id"]))
    recogniser = Recogniser(mp_list_all + gov_entries) if shutil.which("tesseract") and not (args.no_speakers or args.transcript) else None
    if not recogniser and not (args.no_speakers or args.transcript):
        print("tesseract not found: no speaker recognition", file=sys.stderr)
    # The caption comes CAPTION_LAG seconds into a speech. Read LOOKAHEAD seconds ahead (a
    # second reading of the stream), a speaker is known before the picture gets to them and
    # their card starts when they do; live, only when the delay leaves room for it, and not
    # with --fast (the two readings would not keep their distance).
    lead = LOOKAHEAD if recogniser and not (args.fast or args.no_lookahead) and (args.at or args.delay >= LOOKAHEAD + 30) else 0
    # the captions come from a reading of their own (at `lead` ahead, or level with the picture):
    # snapshots taken inside the picture's ffmpeg came too seldom to catch a caption; only with
    # --fast, where a reading at normal speed could not keep up, are they taken there
    ahead = source(base, start + timedelta(seconds=lead), end, args.quality) if recogniser and not args.fast else None
    if recogniser:
        print(f"speakers: captions read {lead} s ahead of the picture" if lead else
              "speakers: captions read level with the picture (cards start when the caption does)", flush=True)
    speaker = {"card": None, "at": None, "mp": None, "until": None}
    pending = []   # speakers recognised ahead of the picture: (moment they begin, update), applied when it gets there
    pending_chair, chair, chair_now = [], {}, {"text": None}   # who runs the sitting, as the picture shows it
    breaks = []    # [start, end or None] by the picture's clock: the comparisons' time (read ahead, so known in time)
    refs = []
    for path in BREAK_REFS:
        try:
            refs.append(Image.open(path).convert("L").resize(THUMB).tobytes())
        except OSError:
            pass
    brk = {"run": None, "misses": 0, "on": False, "first_miss": None, "quiet_from": None}

    def wide_shot(path):
        """How close the picture is to the break's wide shot: the least mean difference to a reference."""
        try:
            px = Image.open(path).convert("L").resize(THUMB).tobytes()
        except OSError:
            return None
        return min(sum(abs(a - b) for a, b in zip(px, r)) / len(px) for r in refs) if refs else None

    def follow_break(seen, score):
        if score is None:
            return
        if score <= BREAK_MATCH:
            brk["misses"], brk["first_miss"] = 0, None
            brk["run"] = brk["run"] or seen
            # the wide shot from the stream's first picture: the sitting has not begun, so at once
            opening = (brk["run"] - start).total_seconds() <= lead + 2 * SNAP_EVERY
            spoken = brk["quiet_from"] and seen < brk["quiet_from"]
            if not brk["on"] and not spoken and (opening or (seen - max(brk["run"], brk["quiet_from"] or brk["run"])).total_seconds() >= BREAK_AFTER):
                brk["on"] = True
                with lock:
                    breaks.append([brk["run"] if opening else max(brk["run"], brk["quiet_from"] or brk["run"]) + timedelta(seconds=BREAK_AFTER), None])
                print(f"{breaks[-1][0]:%H:%M:%S} przerwa: porównania na ekranie", flush=True)
        else:
            brk["misses"] += 1
            brk["first_miss"] = brk["first_miss"] or seen
            if brk["misses"] >= BREAK_ENDS:
                if brk["on"]:
                    with lock:
                        breaks[-1][1] = brk["first_miss"]
                    print(f"{brk['first_miss']:%H:%M:%S} koniec przerwy", flush=True)
                brk.update(run=None, on=False)
    now = {"clock": start}
    district_of = districts().get

    def gov_card(m):
        """A government member from outside the Sejm on the bar: name, party if known, role; no card."""
        return {"custom": True, "gov": True, "name": m["name"], "club": m.get("club"), "role": m.get("gov")}

    def speaker_card(m):
        return {"kind": "mp", "mp": m["id"], "name": m["name"], "club": m.get("club") or "niez.", "title": "Na mównicy",
                "district": district_of(m["id"]), "role": gov_roles.get(str(m["id"])),
                "value": m.get("speeches") or 0, "unit": "wystąpień w kadencji",
                "stats": speaker_stats(m)}

    # a past day (--transcript): who spoke when, from the transcript, instead of reading the screen
    transcript = load_transcript(start.date().isoformat()) if args.transcript else []
    mp_by_id = {m["id"]: m for m in load_mps(ROOT)} if transcript else {}
    points = load_points(start.date().isoformat()) if args.transcript else []
    # a past day: the club each MP had then, with today's as a note where it has changed
    clubs_then = clubs_on(start.date().isoformat()) if transcript else {}

    def follow_transcript(clock):
        on = next((x for x in transcript if x["start"] <= clock < x["end"]), None)
        if on and speaker["mp"] != on["mp"] and on["mp"] in mp_by_id:
            m = mp_by_id[on["mp"]]
            overlay.photo(m["id"])
            card = speaker_card(m)
            then = clubs_then.get(m["id"])
            if then and then != card["club"]:
                card.update(club=then, now=card["club"])
            speaker.update(mp=m["id"], at=on["start"], until=on["end"], card=card)

    def watch():
        done, last = -1, {"mp": None, "seen": None}
        while recogniser:
            time.sleep(0.5)
            # the newest file may still be being written: the ones before it, in order
            numbers = sorted(int(f.stem.split("-")[1]) for f in work.glob("band-*.png") if f.stem.count("-") == 1 and "." not in f.stem)
            todo = [x for x in numbers[:-1] if x > done]
            if not ahead:
                # from the picture itself only the latest counts (as it is on screen now); the rest
                # would be a backlog that makes every name come later
                for x in todo[:-1]:
                    (work / f"band-{x}.png").unlink(missing_ok=True)
                todo = todo[-1:]
            for i in todo:
                path = work / f"band-{i}.png"
                done = i
                text = read(path)
                m = recogniser.match(text)
                if re.search(r"sejmu", text, re.I):   # a chair's caption: the Presidium first
                    m = recogniser.match(text, only=PRESIDIUM) or m
                path.unlink(missing_ok=True)
                path.with_suffix(".ocr.png").unlink(missing_ok=True)
                thumb = work / f"thumb-{i}.png"
                if ahead and refs:
                    follow_break(start + timedelta(seconds=lead + SNAP_EVERY * i), wide_shot(thumb))
                thumb.unlink(missing_ok=True)
                if not m:
                    continue
                # the chair: their caption says "Marszałek / Wicemarszałek Sejmu (RP)" where a speaker's
                # names their club; who runs the sitting, not a speaker ("Sejmu" survives the OCR, "Marszałek" often not)
                if m and re.search(r"sejmu", text, re.I):
                    role = "wicemarszałek" if re.search(r"wice", text, re.I) else "marszałek"
                    seen_chair = start + timedelta(seconds=lead + SNAP_EVERY * i) if ahead else now["clock"]
                    if chair.get("mp") != m["id"]:
                        club = CHAIR_CLUB.get(m.get("club"), club_short(m.get("club") or ""))
                        print(f"{seen_chair:%H:%M:%S} obrady prowadzi: {role} {m['name']} ({club})", flush=True)
                        with lock:
                            pending_chair.append((seen_chair, {"mp": m["id"], "text": f"Obrady prowadzi: {role} {m['name']} · {club}"}))
                        chair["mp"] = m["id"]
                    continue
                # the moment of that picture: read ahead, from its number (that ffmpeg writes one
                # every SNAP_EVERY seconds of the stream); from the picture itself, the picture's
                # clock now (its file numbers run ahead at the start and do not keep time)
                seen = start + timedelta(seconds=lead + SNAP_EVERY * i) if ahead else now["clock"]
                # the caption stays a few seconds: one card per speaker, not one per snapshot
                who = m["id"] or m["name"]   # a minister from outside the Sejm has no MP id
                if last["mp"] == who and (seen - last["seen"]).total_seconds() < 60:
                    continue
                last.update(mp=who, seen=seen)
                # when they began; never before the picture, where a card would start halfway through
                began = max(seen - timedelta(seconds=CAPTION_LAG if lead else 0), now["clock"])
                print(f"{began:%H:%M:%S} na mównicy: {m['name']} ({m.get('club')})"
                      f"{f', napis o {seen:%H:%M:%S}' if lead else ''}", flush=True)
                if m["id"]:
                    overlay.photo(m["id"])
                with lock:
                    pending.append((began, {"mp": m["id"], "at": began, "until": None,
                                            "card": speaker_card(m) if m["id"] else gov_card(m)}))
                    # someone has the floor: a break on screen ends when they began, and none starts for a while
                    if brk["on"] and breaks and breaks[-1][1] is None:
                        breaks[-1][1] = max(began, breaks[-1][0])
                        print(f"{breaks[-1][1]:%H:%M:%S} koniec przerwy (mówca)", flush=True)
                    brk.update(on=False, run=None, misses=0, quiet_from=seen + timedelta(seconds=BREAK_NO_SPEAKER))
    if not transcript:
        threading.Thread(target=watch, daemon=True).start()
    time.sleep(1)

    picks, turns = {}, {}
    showing = {"until": 0.0, "speaker": None, "start": 0.0}   # when the card on screen goes; the speaker card's turn

    # Who was speaking and who ran the sitting, kept on disk (STATE) when they change, so a restart
    # within RESTORE_WITHIN (a dropped connection, a new version) names them again at once rather
    # than waiting for the broadcast's next caption. Live only, for the same sitting.
    def save_state():
        try:
            STATE.parent.mkdir(parents=True, exist_ok=True)
            STATE.write_text(json.dumps({
                "saved": datetime.now(WARSAW).isoformat(), "sitting": n,
                "speaker": {"mp": speaker["mp"], "at": speaker["at"].isoformat()} if speaker.get("mp") and speaker.get("at") else None,
                "chair": {"text": chair_now.get("text"), "mp": chair_now.get("mp")} if chair_now.get("text") else None}))
        except Exception as e:
            print(f"stan: nie zapisano ({e})", file=sys.stderr, flush=True)

    def restore_state():
        try:
            st = json.loads(STATE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if st.get("sitting") != n or datetime.now(WARSAW) - datetime.fromisoformat(st["saved"]) > timedelta(seconds=RESTORE_WITHIN):
            return
        sp = st.get("speaker")
        m = sp and next((x for x in load_mps(ROOT) if x["id"] == sp["mp"]), None)
        if m:
            at = datetime.fromisoformat(sp["at"])
            speaker.update(mp=m["id"], at=at, until=None, card=speaker_card(m))
            # their card was shown before the restart: not again
            showing.update(speaker=at, start=at.timestamp() - SPEAKER_SECONDS)
            print(f"stan: mówca przywrócony: {m['name']} (od {at:%H:%M})", flush=True)
        if st.get("chair"):
            chair_now.update(text=st["chair"]["text"], mp=st["chair"].get("mp"))
            if st["chair"].get("mp"):
                chair["mp"] = st["chair"]["mp"]
            print(f"stan: prowadzący przywrócony: {st['chair']['text']}", flush=True)

    if not args.at:
        restore_state()

    # the AI summaries of bills (tools/live_ai.py): a card now and then in the debate on a bill,
    # and full screen before its votes
    summaries = live_ai.Summaries()
    print(f"streszczenia AI: {len(summaries.by_root)}", flush=True)
    ai_turn = {"at": -1e9, "n": 0, "cards": {}}

    def ai_card(clock):
        """The next AI card of the bill debated by the plan, at most once in AI_CARD_EVERY
        seconds (the summary, then its main changes, in turn), or None."""
        if clock.timestamp() - ai_turn["at"] < AI_CARD_EVERY:
            return None
        late, why, x = where(clock)
        got = summaries.get(x["prints"]) if x and not x["vote"] and x.get("prints") else None
        if not got:
            return None
        root, entry = got
        if root not in ai_turn["cards"]:   # made once: the overlay keeps a drawn card by the object
            ai_turn["cards"][root] = live_ai.cards(root, entry, plan_label(x, druk=False))
        ai_turn["at"] = clock.timestamp()
        ai_turn["n"] += 1
        both = ai_turn["cards"][root]
        return both[(ai_turn["n"] - 1) % len(both)]

    def bill_card(clock):
        """A card pointing to the print debated by the plan ("Przeczytaj ustawę, o której
        debatują: sejmomat.pl/3278"), or None outside a debate with a print. `where` is defined
        later in main(), by the time cards are drawn."""
        late, why, x = where(clock)
        if not x or x["vote"] or not x.get("prints"):
            return None
        is_bill = re.search(r"ustaw", x["text"], re.I)
        return {"kind": "promo", "title": "Teraz w debacie",
                "headline": "Przeczytaj ustawę, o której debatują" if is_bill else "Przeczytaj, nad czym debatują",
                "text": f"{plan_label(x, druk=False)} ({'wg tablicy w sali obrad' if x.get('board') else 'wg harmonogramu obrad'})",
                "url": f"sejmomat.pl/{x['prints'][0]}"}

    # Sejmowa liga, the fantasy game (server/fantasy.php): its leaders, looked at every LEAGUE_EVERY
    # seconds, for a card now and then and a break's screen with the leading squad
    league = {"data": None, "best": [], "shown": {"card": 0.0, "screen": 0.0}}
    break_best = {}   # a break's slot: the league's best MPs shown in it, or None
    cmp_picks, cmp_turn = {}, {"n": 0, "club": 0}   # a break's slot: its comparison; the turns so far, all breaks

    def break_compare(key):
        """The comparison for a break's slot (key: the break's start, the slot), chosen once: clubs and
        a random pair of MPs taking turns, the clubs' in order over the day, each once before any comes
        again. Counted as they are shown, not from the slot's place in the turn of nine: slots whose own
        screen was missing, and a pair's turn before the photos were in, fell back to the comparison of
        the slot before, the same one twice in a break (17 November 2026)."""
        if key not in cmp_picks:
            for old in [k for k in cmp_picks if k[0] != key[0]]:   # earlier breaks'
                del cmp_picks[old]
            n = cmp_turn["n"]
            cmp_turn["n"] += 1
            c = mp_pair(key) if (n % 2 or not compares) and mp_pool else None
            if c is None and compares:
                c = compares[cmp_turn["club"] % len(compares)]
                cmp_turn["club"] += 1
            cmp_picks[key] = c
        return cmp_picks[key]

    def best_mps():
        """The league's best MPs: [(title, rows)] for the latest kolejka with points and the season,
        each MP by their best position in each kolejka; one list while they are the same. A kolejka
        not yet scored (its sitting just begun: no points, 17 November 2026) is left out, so the
        previous one's are shown."""
        def get(path):
            with urllib.request.urlopen(LEAGUE_DATA + path, timeout=20) as r:
                return json.load(r)
        game = get("game.json")
        played = game.get("played") or []
        if not played:
            return []
        names, positions = game.get("mps", {}), game.get("positions", [])
        season, done = Counter(), []
        for k in played:
            pts = get(f"points/{k['id']}.json")
            if not any(p > 0 for x in pts["mps"].values() for p in x["p"]):
                continue
            done.append((k, pts["mps"]))
            best = {mp: max(range(len(x["p"])), key=lambda i: x["p"][i]) for mp, x in pts["mps"].items()}
            for mp, i in best.items():
                season[mp] += pts["mps"][mp]["p"][i]

        def rows(scored):
            return [{"mp": int(mp), "name": names.get(mp, [mp])[0], "club": (names.get(mp) or ["", "niez."])[1], "value": value}
                    for mp, value in scored[:9]]
        if not done:
            return []
        k, pts_k = done[-1]
        # the kolejka: the best MP in each position, a different MP for each (one MP may top several),
        # ties drawn at random (many score the same capped most as a Buntownik)
        per_pos, taken = [], set()
        for i, pos in enumerate(positions):
            free = [m for m in pts_k if m not in taken]
            if not free:
                break
            top = max(pts_k[m]["p"][i] for m in free)
            mp = random.choice([m for m in free if pts_k[m]["p"][i] == top])
            taken.add(mp)
            per_pos.append((top, mp, f"{top} pkt · {pos}"))
        per_pos.sort(key=lambda x: -x[0])   # by points: the ranks read 1, 2, 3
        out = [(f"Sejmowa liga: najlepsi na {k.get('number') or ''}. posiedzeniu".replace(" .", ""),
                rows([(mp, value) for _, mp, value in per_pos]))]
        if len(done) > 1:
            # equal points in a random order, not by id
            order = sorted(season.items(), key=lambda kv: (-kv[1], random.random()))
            out.append(("Sejmowa liga: najlepsi posłowie sezonu", rows([(mp, f"{p} pkt") for mp, p in order])))
        return out

    def load_league():
        while True:
            try:
                with urllib.request.urlopen(LEAGUE_URL, timeout=20) as r:
                    got = json.load(r)
                # nothing to show until someone has points (a new season)
                league["data"] = got if any(r.get("total") for r in got.get("top") or []) else None
            except Exception as e:
                print(f"liga: nie wczytano rankingu ({e})", file=sys.stderr, flush=True)
            try:
                league["best"] = best_mps()
            except Exception as e:
                print(f"liga: nie wczytano punktów posłów ({e})", file=sys.stderr, flush=True)
            time.sleep(LEAGUE_EVERY)

    def best_due(where, now_ts):
        """The league's best MPs for a card or a break's screen, when MP_STATS_EVERY has passed
        since that place last showed them; in turn, the kolejka's and the season's."""
        if not league["best"] or now_ts - league["shown"][where] < MP_STATS_EVERY:
            return None
        league["shown"][where] = now_ts
        i = league["shown"][f"{where}_n"] = league["shown"].get(f"{where}_n", -1) + 1
        return league["best"][i % len(league["best"])]
    if not args.demo:
        threading.Thread(target=load_league, daemon=True).start()

    def league_card():
        """The game's three leaders on a podium, with its address."""
        d = league["data"]
        if not d:
            return None
        return {"kind": "podium", "title": "Sejmowa liga: podium", "places": d["top"][:3], "url": "sejmomat.pl/fantasy",
                "note": f"graczy: {d['players']}"}

    def league_scene(t, length):
        """A break's screen: the leading squad, a row per position with its MPs, the points they
        made in the latest kolejka; always with the game's address."""
        d = league["data"]
        lead = d and d.get("leader")
        if not lead:
            return None
        if not any(r["points"] for r in lead["rows"]):
            # the kolejka not scored yet (its sitting just begun): the table so far, not a squad of zeros
            rows = [(f"{r['rank']}.", r["nick"], f"{r['total']} pkt", "todo") for r in d["top"][:9]]
            return overlay.list_scene("Sejmowa liga: czołówka", f"punkty w sezonie · graczy: {d['players']} · sejmomat.pl/fantasy",
                                      rows, t, length)
        names = {m["id"]: m["name"] for m in load_mps(ROOT)} if not league.get("names") else league["names"]
        league["names"] = names
        singular = ["Mówca", "Buntownik", "Lojalista", "Klikacz", "Zwycięzca", "Opozycjonista"]
        seats = [{"mp": r["mp"], "name": names.get(r["mp"], str(r["mp"])), "pos": r["pos"], "points": r["points"],
                  "captain": r.get("captain"), "label": singular[r["pos"]] if r["pos"] < len(singular) else ""} for r in lead["rows"]]
        last = f"{lead['number']}. posiedzenie" if lead.get("number") else "ostatnia kolejka"
        sub = f"w sezonie {lead['total']} pkt · punkty: {last} · sejmomat.pl/fantasy"
        return overlay.league_hall((lead["nick"], lead["kolejka"], lead["total"]), f"Lider ligi: {lead['nick']}", sub, seats, t, length)

    def pick(slot, clock):
        """The card for a slot, chosen once: while an MP has been speaking a while (a longer
        speech), the next of their club's cards; otherwise the next of the general turn."""
        if slot not in picks:
            sp, at = speaker["card"], speaker["at"]
            # their constituency's MPs first (once a speech), then their club's cards in the club's turn
            region = region_of.get(sp.get("mp")) if sp else None
            pool = by_club.get(sp["club"]) if sp else None
            speaking = sp and club_after <= (clock - at).total_seconds() < SPEAKER_BAR and not (speaker["until"] and clock > speaker["until"])
            cloud = clouds.get(str(sp.get("mp"))) if sp else None
            if speaking and region and ("region", at) not in turns:
                turns[("region", at)] = True
                picks[slot] = region
            elif speaking and cloud and ("cloud", at) not in turns:
                turns[("cloud", at)] = True
                picks[slot] = {"kind": "cloud", "title": "Ulubione słowa", "mp": sp["mp"], "name": sp["name"], "club": sp["club"],
                               "words": cloud, "note": "częściej niż reszta sali · cała kadencja"}
            elif (ai := ai_card(clock)) is not None:   # the debated bill's AI summary, now and then
                picks[slot] = ai
            elif speaking and pool:
                i = turns[sp["club"]] = turns.get(sp["club"], -1) + 1
                picks[slot] = pool[i % len(pool)]
            else:
                i = turns["*"] = turns.get("*", -1) + 1
                bill = bill_card(clock) if promos and i % BILL_CARD_EVERY == 2 else None
                lead = league_card() if promos and not bill and i % LEAGUE_CARD_EVERY == 4 else None
                best = best_due("card", clock.timestamp()) if promos and not bill and not lead else None
                if best:
                    picks[slot] = {"kind": "top5", "title": best[0], "text": "sejmomat.pl/fantasy", "rows": best[1][:5]}
                elif bill:
                    picks[slot] = bill
                elif lead:
                    picks[slot] = lead
                elif promos and i % PROMO_EVERY == PROMO_EVERY - 1:
                    picks[slot] = promos[(i // PROMO_EVERY) % len(promos)]
                else:
                    j = turns["facts"] = turns.get("facts", -1) + 1
                    picks[slot] = facts[j % len(facts)]
        return picks[slot]

    # the sitting's agenda (data/proceedings.json, kept up to date by git pull), for the breaks' list
    try:
        from sejmomat import agenda as _agenda
        planned = [it for g in (_agenda.by_sitting().get(n) or {}).get("groups", []) for it in g["items"]]
    except Exception as e:
        print(f"no agenda: {e}", file=sys.stderr)
        planned = []

    def vote_prints(v):
        return set(re.findall(r"\d+(?:-[A-Za-z0-9]+)?", " ".join(m[1] for m in re.finditer(
            r"druk(?:i|ów)?\s+nr\s+([\d\-A-Za-z ,i]+)", v.get("title") or ""))))

    agenda_turn = {"n": 0, "slot": None}

    # the planned timetable ("Przybliżony czas rozpatrywania punktów", sejmomat/agenda.py): from
    # the API, which has it while the sitting is current, every PLAN_EVERY seconds; for a past day
    # the copy kept in data/proceedings.json. Where the sitting is against it: tools/live_plan.py
    timetable = {"slots": [], "late": None, "manual": None}   # manual: (when, delay), from "!nowypunkt" / "!poprzednipunkt"

    def load_plan():
        try:
            from sejmomat import agenda as _agenda
            got = get_or_none(f"proceedings/{n}") if n else None
            slots = _agenda.timetable(got["schedule"]) if got and got.get("schedule") else _agenda.timetables().get(n, [])
            with lock:
                timetable["slots"] = live_plan.slots_of(slots)
            return bool(slots)
        except Exception as e:
            print(f"harmonogram: nie wczytano ({e})", file=sys.stderr, flush=True)
            return False

    if load_plan():
        print(f"harmonogram: {len(timetable['slots'])} pozycji", flush=True)

    def refresh_plan():
        while True:
            time.sleep(PLAN_EVERY)
            load_plan()
            summaries.load()   # data/ai/bills.json, new ones arriving with git pull
    if not args.at:
        threading.Thread(target=refresh_plan, daemon=True).start()

    # The agenda board in the hall (tools/live_board.py): read from its own ffmpeg, as far ahead of
    # the picture as the captions, so what it says is known when the picture gets there. It names the
    # item under way (the plan's guess, corrected: where()) and who speaks next (the lineup on the bar).
    board = {"log": [], "point": None, "cand": None, "speaker": None, "items": {}, "slots": {}, "state": None,
             "starts": []}   # starts: (moment, item, "questions" | "speeches", the clock then) per speaker
    board_lead = lead if recogniser else (LOOKAHEAD if not (args.fast or args.no_lookahead) and (args.at or args.delay >= LOOKAHEAD + 30) else 0)
    board_src = None
    if BOARD_ENC != "off" and shutil.which("tesseract") and not (args.fast or args.transcript):
        try:
            board_src = source(re.sub(r"/ENC\d+/", f"/{BOARD_ENC}/", base), start + timedelta(seconds=board_lead), end, 384)
            print(f"tablica: {BOARD_ENC}, czytana {board_lead} s przed obrazem", flush=True)
        except Exception as e:
            print(f"tablica: bez niej ({e})", file=sys.stderr, flush=True)
    board_matcher = live_board.Matcher(mp_list_all)
    lineup_state = {"head": None, "since": -1e9}

    def follow_board(seen, st):
        """A reading of the board at the picture's moment `seen`: kept for board_at(); a new item only
        once read twice running and on today's timetable (an OCR slip, "Pkt 153." for 13, must not move
        the plan); a change of item or speaker written to the log (for tools/plan_bench.py)."""
        st = dict(st)
        p = st["point"]
        with lock:
            valid = {x for sl in timetable["slots"] for x in sl["points"]}
        if p is not None and (p not in valid if valid else p > 99):
            st["point"] = p = None
        if p is not None and p != board["point"]:
            if board["cand"] == p:
                board["point"], board["cand"] = p, None
                print(f"{seen:%H:%M:%S} tablica: punkt {p}", flush=True)
            else:
                board["cand"] = p
                st["point"] = board["point"]
        elif p is not None:
            board["cand"] = None
        if st["kind"] in ("item", "point") and st["point"] and st["text"]:
            board["items"][st["point"]] = (st["text"], st["prints"])
        who = st["speaker"] and st["speaker"]["name"]
        if st["kind"] in ("list", "single", "questions") and who != board["speaker"]:
            board["speaker"], board["since"], board["allot"] = who, seen, None
            if who and st["kind"] == "list":   # timed per list: questions and speeches apart
                board["starts"].append((seen, st["point"], list_kind(st), st["clock"]))
                del board["starts"][:-200]
            nxt = st["queue"][0]["name"] if st["queue"] else None
            role = f", {st['role']}" if st["role"] else ""
            print(f"{seen:%H:%M:%S} tablica: {'przemawia ' + who + role if who else 'nikt nie przemawia'}"
                  f"{'; następny: ' + nxt if nxt else ''}", flush=True)
        st["since"] = board.get("since") if who and who == board["speaker"] else None
        if who and st.get("clock") and st["clock"] > 0 and (seen - board["since"]).total_seconds() <= 30:
            # the time given: what the clock showed as they began (its first readings), to half a minute
            board["allot"] = max(board.get("allot") or 0, -(-st["clock"] // 30) * 30)
        st["allot"] = board.get("allot") if who else None
        with lock:
            board["log"].append((seen, st))
            if len(board["log"]) > 400:
                del board["log"][:200]

    def watch_board():
        """The board's frames as ffmpeg writes them (file n: BOARD_EVERY * n seconds in), read by
        Tesseract only when the picture has changed (a few times a minute)."""
        done, prev = -1, work / "board-prev.png"
        while True:
            time.sleep(1)
            numbers = sorted(int(f.stem[6:]) for f in work.glob("board-*.png") if f.stem[6:].isdigit())
            for i in [x for x in numbers[:-1] if x > done]:   # the newest may still be being written
                done = i
                path = work / f"board-{i}.png"
                seen = start + timedelta(seconds=board_lead + live_board.BOARD_EVERY * i)
                try:
                    if board["state"] is None or live_board.changed(prev if prev.exists() else None, path):
                        board["state"] = live_board.parse(live_board.ocr(path), board_matcher)
                        fresh = board["state"]
                        board["clock_at"] = (seen, fresh.get("clock"))
                        path.replace(prev)
                    else:
                        # the text as before; the clock read again (it moves every second: the card's timer),
                        # every CLOCK_EVERY seconds, counted on from the last reading between
                        last = board.get("clock_at")
                        # only while someone has the floor: the clock means nothing during votes or a break
                        if board["state"].get("speaker") is None:
                            value = None
                        elif not last or (seen - last[0]).total_seconds() >= CLOCK_EVERY:
                            value = live_board.read_clock(path)
                            board["clock_at"] = (seen, value)
                        else:
                            value = None if last[1] is None else last[1] - (seen - last[0]).total_seconds()
                        fresh = {**board["state"], "clock": value}
                        path.unlink(missing_ok=True)
                    follow_board(seen, fresh)
                except Exception as e:   # the board is a help: never the stream's end
                    print(f"tablica: {e}", file=sys.stderr, flush=True)
                    path.unlink(missing_ok=True)
    if board_src:
        threading.Thread(target=watch_board, daemon=True).start()

    def board_at(clock):
        """What the board said at the picture's `clock` (its last reading up to then), or None:
        no reading, or the last one too old (BOARD_FRESH)."""
        if not board_src:
            return None
        with lock:
            for seen, st in reversed(board["log"]):
                if seen <= clock:
                    return st if (clock - seen).total_seconds() <= BOARD_FRESH else None
        return None

    def board_reading(clock):
        """(the moment it was read, what the board said) for the picture's `clock`, or None (board_at)."""
        if not board_src:
            return None
        with lock:
            for seen, st in reversed(board["log"]):
                if seen <= clock:
                    return (seen, st) if (clock - seen).total_seconds() <= BOARD_FRESH else None
        return None

    def speaking_time(clock, who, since):
        """(seconds spoken, seconds given or None) for the card's clock: counted from `since` (when the
        speaker began, by the caption or the transcript); when the board's speaker is `who` (an MP's id
        or a name) and its clock was read with the time given, from the board instead (its countdown,
        carried on to the picture's moment, taken from the time given)."""
        spoken = max(0.0, (clock - since).total_seconds())
        got = board_reading(clock)
        if not got:
            return spoken, None
        seen, st = got
        b = st.get("speaker")
        if not b or st.get("clock") is None or who not in (b.get("mp"), b.get("name")):
            return spoken, None
        allot = st.get("allot")
        if not allot:
            return spoken, None
        return max(0.0, allot - (st["clock"] - (clock - seen).total_seconds())), allot

    def board_slot(st, plan_slot, naive, late):
        """The timetable's slot for the item the board names (the plan's own when it agrees; of several
        for that item, the nearest to the plan's time), marked "board"; an item the timetable has no
        slot for, made up from what the board said of it (its words and prints, if it showed them)."""
        p = st["point"]
        with lock:
            found = [sl for sl in timetable["slots"] if p in sl["points"] and not sl["vote"]]
        if plan_slot in found:
            pick = plan_slot
        elif found:
            pick = min(found, key=lambda sl: abs(sl["start"] - (naive - late)))
        else:
            text, prints = board["items"].get(p, ("", []))
            key = ("made", p, text)
            if key not in board["slots"]:
                board["slots"][key] = {"points": [p], "text": text, "vote": False, "prints": prints,
                                       "start": naive, "end": naive, "board": True}
            return board["slots"][key]
        if id(pick) not in board["slots"]:
            board["slots"][id(pick)] = {**pick, "board": True}
        return board["slots"][id(pick)]

    mp_of = {m["id"]: m for m in mp_list_all}

    def board_speaker(clock):
        """Who the board says has the floor at `clock`, as the bar shows a speaker: (card, since) or
        None. A backup for the caption reader, which names a speaker only when the camera gives their
        caption (10-15 s in, not at all for some): an MP gets the bar as from a caption (no card: those
        start from the caption), anyone else their name and role as the board gives them. Not in
        question time: the asker and the minister take turns and the board does not say whose it is."""
        st = board_at(clock)
        if not st or st["kind"] not in ("list", "single") or not st["speaker"] or not st.get("since"):
            return None
        b = st["speaker"]
        if b["mp"] in mp_of:
            card = speaker_card(mp_of[b["mp"]])
        else:
            card = {"custom": True, "name": b["name"], "club": None, "board_role": st.get("role")}
        return card, st["since"], b["mp"] or b["name"]

    def list_kind(st):
        """A list of speakers as the board labels it: a round of questions ("Pytanie zadaje poseł:", about
        a minute each) or speeches (club statements and the debate, minutes each), timed apart."""
        return "questions" if (st.get("label") or "").lower().startswith("pytanie") else "speeches"

    def list_end(st, clock):
        """When the board's list of speakers should be over, in words ("koniec pytań ok. 21:40"), or
        None: the speeches still to come ("pozostało N", the speaker counted) times the median length
        of this list's latest ones, less what the current speaker has already spoken, rounded up to 5 min."""
        if not st.get("left"):
            return None
        kind = list_kind(st)
        mine = [(t, clk) for t, p, k, clk in board["starts"] if p == st["point"] and k == kind]
        gaps = [(b[0] - a[0]).total_seconds() for a, b in zip(mine, mine[1:])]
        gaps = [g for g in gaps if 15 <= g <= 1200][-LIST_SAMPLES:]
        if len(gaps) >= 2:
            each = sorted(gaps)[len(gaps) // 2]
        elif mine and mine[-1][1] and mine[-1][1] > 0:
            each = mine[-1][1]   # the speaking time the clock showed as the speaker began
        else:
            each = LIST_DEFAULT[kind]
        if st["speaker"] and board.get("since"):
            left = max(0, each - (clock - board["since"]).total_seconds()) + (st["left"] - 1) * each
        else:
            left = st["left"] * each
        end = clock + timedelta(seconds=left)
        end += timedelta(minutes=(5 - end.minute % 5) % 5, seconds=-end.second, microseconds=-end.microsecond)
        return f"koniec {'pytań' if kind == 'questions' else 'wystąpień'} ok. {end:%H:%M}"

    def lineup_now(clock):
        """The lineup for the bar at `clock`: (heads, rows, "i jeszcze N" or None, how far unfolded),
        or None when the board shows no list. Folded it names the next speaker; it unfolds into the
        next LINEUP_ROWS for LINEUP_FOR seconds when the next one changes (someone new has the floor)
        and once in every LINEUP_EVERY."""
        st = board_at(clock)
        if not st or st["kind"] != "list" or not st["queue"]:
            return None
        q, ts = st["queue"], clock.timestamp()
        head = q[0]["name"]
        if lineup_state["head"] != head:
            # the first list after a start is not news: no unfolding for it
            lineup_state.update(head=head, since=ts if lineup_state["head"] is not None else -1e9)
        rows = [(x["name"], x["club"]) for x in q[:LINEUP_ROWS]]
        more = None
        if st["left"] is not None:
            rest = st["left"] - (1 if st["speaker"] else 0) - len(rows)
            more = f"i jeszcze {people(rest)}" if rest > 0 else None

        def window(s0):   # 0 → 1 → 0 over a turn of LINEUP_FOR seconds starting at s0
            t = ts - s0
            return max(0.0, min(1.0, min(t, LINEUP_FOR - t) / LINEUP_ANIM)) if 0 <= t < LINEUP_FOR else 0.0
        unfold = 0.0
        if len(rows) > 1 or more:
            unfold = max(window(lineup_state["since"]), window(ts - (ts - LINEUP_PHASE) % LINEUP_EVERY))
        questions = (st["label"] or "").lower().startswith("pytanie")
        heads = ("Następne pytanie", "Kolejne pytania") if questions else ("Następny mówca", "Kolejni mówcy")
        try:   # a help, drawn every frame: never the stream's end
            end = list_end(st, clock)
        except Exception:
            end = None
        return heads, rows, more, round(unfold * 12) / 12, end

    def where(clock):
        """(how late the sitting runs, the slot it is in by the plan) at the picture's `clock`;
        a change of the delay written to the log."""
        with lock:
            slots = timetable["slots"]
            votes_now = [v for v in votes if warsaw(v["date"]) <= clock]
        if not slots:
            return timedelta(0), None, None
        naive = clock.replace(tzinfo=None)
        late, why = live_plan.delay(slots, votes_now, naive, timetable["manual"])
        shown_late = late if abs(late) >= live_plan.OVERRUN else timedelta(0)
        # the log: when the delay as written changes ("ok. 25 min"), not when it grows by a fraction of
        # a second (while a voting block has not begun, the delay is the time since its start: every
        # frame wrote the same line, 6 November 2026)
        said = (f"opóźnienie {live_plan.minutes(shown_late)}" + (" (głosowania jeszcze się nie zaczęły)" if why == "czeka" else "")
                if shown_late > timedelta(0) else "przed czasem" if shown_late < timedelta(0) else "zgodnie z planem")
        if said != timetable.get("said"):
            timetable["said"] = said
            print(f"{clock:%H:%M} harmonogram: {said}", flush=True)
        timetable["late"] = shown_late
        slot = live_plan.current(slots, naive, late)
        # the board in the hall says which item is under way: it, rather than the plan's guess
        st = board_at(clock)
        if st and st.get("point"):
            slot = board_slot(st, slot, naive, late)
        elif points:
            # a replay: the transcript says which item each statement was on; between two of them (up to
            # TRANSCRIPT_GAP) the item goes on; past that (a break, votes) the plan's guess again
            on = next((x for x in reversed(points) if x["start"] <= clock), None)
            if on and clock <= on["end"] + TRANSCRIPT_GAP:
                base = board_slot({"point": on["point"]}, slot, naive, late)
                slot = board["slots"].setdefault(("transcript", id(base)), {**base, "src": "transcript"})
        return late, why, slot

    def plan_line(slot, over, clock):
        """The bar's line under a speaker: the item on by the plan, and now and then (PLAN_INFO_FOR
        seconds in every PLAN_INFO_EVERY) where that comes from and how late the sitting runs."""
        if clock.timestamp() % PLAN_INFO_EVERY < PLAN_INFO_FOR:
            if slot.get("board"):   # the item from the board in the hall; the delay is still the plan's
                src = "wg stenogramu" if slot.get("src") == "transcript" else "wg tablicy w sali obrad"
                return f"Punkt {src}" + (f" · harmonogram: {over}" if over else "")
            return "Wg harmonogramu obrad" + (f" · {over}" if over else " · zgodnie z planem")
        return plan_label(slot)

    def plan_label(slot, druk=True):
        """"Punkt 5 · o systemie oświaty · druk nr 3278": the law's subject, capitalised unless it
        begins with "o", and the bill's print."""
        def short(t):   # a very long one shortened (the bar scrolls a long line; a break's row cuts it)
            t = textwrap.shorten(live_plan.subject(short_title(t)), 220, placeholder="…")
            return t if t.startswith("o ") else live_chat.first_upper(t)
        text = live_plan.label(slot, short)
        if druk and slot.get("prints") and not slot["vote"] and not text.endswith("(cd.)"):
            text += f" · druk nr {slot['prints'][0]}"
        return text

    # a club changer's path (Overlay.club_path): their club history from the site's API, fetched once in
    # the background the first time they are on the card; {mp: card, or None while fetching, or False}
    paths = {}
    # a successor's predecessor (Overlay.seat, "Mandat po"), from the same file's "mandate"; {mp: card or False}
    seats = {}
    path_pool = ThreadPoolExecutor(max_workers=1)

    def fetch_path(mp, name):
        try:
            local = ROOT / "site" / "api" / "v1" / "mps" / f"{mp}.json"
            if local.exists():
                data = json.loads(local.read_text(encoding="utf-8"))
            else:
                with urllib.request.urlopen(urllib.request.Request(PATH_URL.format(mp), headers={"User-Agent": "sejmomat-live"}), timeout=20) as r:
                    data = json.load(r)
            after = (data.get("mandate") or {}).get("after")
            seats[mp] = {"kind": "seat", "title": "Mandat po", "mp": after["id"], "name": after["name"],
                         "club": after.get("club"), "reason": after.get("reason"), "deceased": after.get("deceased"),
                         "date": after.get("date"), "since": after.get("since")} if after else False
            hist = data.get("clubHistory") or []
            # a club renamed (Polska2050-TD -> Polska2050) is not a change: its rows are merged into one, under
            # the later name, its dates and votes together (the owner, 4 December 2026: no "zmiana nazwy" on air)
            rows = []
            for h in hist:
                row = {"club": h["club"], "from": h["from"][:10], "to": h["to"][:10], "votes": h.get("votes", 0)}
                if h.get("rename") and rows:
                    rows[-1].update(club=row["club"], to=row["to"], votes=rows[-1]["votes"] + row["votes"])
                else:
                    rows.append(row)
            n = len(rows) - 1
            if not rows or not n:
                paths[mp] = False
                return
            rows[-1]["now"] = True
            word = "zmiana" if n == 1 else "zmiany" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else "zmian"
            paths[mp] = {"kind": "path", "title": "Ścieżka klubowa", "club": rows[-1]["club"], "name": name,
                         "summary": f"{n} {word} klubu w kadencji", "rows": rows}
        except Exception as e:
            print(f"ścieżka klubowa {mp}: nie wczytano ({e})", file=sys.stderr, flush=True)
            paths[mp] = False
            seats.setdefault(mp, False)

    def club_path(mp, name):
        """The path card for an MP, or None (not fetched yet: the fetch starts; no changes; failed)."""
        if mp not in paths:
            paths[mp] = None
            path_pool.submit(fetch_path, mp, name)
        return paths[mp] or None

    def seat_card(mp, name):
        """The "Mandat po" card for an MP who took up a seat during the term, or None (same fetch as the path)."""
        club_path(mp, name)
        return seats.get(mp) or None

    def point_head(slot):
        """(tag, title) of an item for the cards: ("PUNKT 19", "O ustanowieniu…"), "WG PLANU" added when it
        is the plan's guess, ("GŁOSOWANIA", "") for a block of votes."""
        if slot["vote"]:
            return "GŁOSOWANIA", ""
        pts = slot["points"]
        head = (f"PUNKT {pts[0]}" if len(pts) == 1 else f"PUNKTY {pts[0]}–{pts[-1]}") if pts else None
        if head and not slot.get("board"):
            head += " WG PLANU"
        text = plan_label(slot, druk=False)
        title = text.partition(" · ")[2] if " · " in text else ("" if pts else text)
        return head, title[:1].upper() + title[1:]

    def card_band(slot, over, clock):
        """The speaker card's band (Overlay.speaker_base): (tag, title, print) for the item on, from the
        board in the hall or the plan; now and then (PLAN_INFO_*) where it comes from and the delay."""
        if not slot:
            return None
        if slot["vote"]:
            return ("GŁOSOWANIA", "", None)
        pts = slot["points"]
        head = (f"PUNKT {pts[0]}" if len(pts) == 1 else f"PUNKTY {pts[0]}–{pts[-1]}") if pts else ""
        if clock.timestamp() % PLAN_INFO_EVERY < PLAN_INFO_FOR:
            # now and then: where the item comes from, and how late the sitting runs
            said = ("Według stenogramu" if slot.get("src") == "transcript" else
                    "Według tablicy w sali obrad" if slot.get("board") else "Według harmonogramu obrad")
            return (head or None, said + (f" · {over}" if over else ""), None)
        if head and not slot.get("board"):
            head += " WG PLANU"
        text = plan_label(slot, druk=False)
        title = text.partition(" · ")[2] if " · " in text else ("" if pts else text)
        title = title[:1].upper() + title[1:]
        printed = f"druk {slot['prints'][0]}" if slot.get("prints") and not title.endswith("(cd.)") else None
        return (head or None, title, printed)

    def card_chair():
        """(name, club) of who runs the sitting, from the bar's "Obrady prowadzi: …" line, or None."""
        m = re.match(r"Obrady prowadzi: (?:wice)?marszałek (.+?)(?: · (.+))?$", chair_now["text"] or "")
        return (m[1], m[2]) if m else None

    def card_facts(sp, since):
        """The speaker card's facts, labels over values: an MP's constituency, since when, how many
        speeches; anyone else what the board says they are."""
        if sp.get("custom"):
            return ([("FUNKCJA", sp["board_role"])] if sp.get("board_role") else []) + [("NA MÓWNICY OD", f"{since:%H:%M}")]
        m = re.search(r"(\d+)\s*\(([^)]+)\)", sp.get("district") or "")
        out = [("OKRĘG", f"{m[1]} · {m[2]}" if m else sp["district"])] if sp.get("district") else []
        return out + [("NA MÓWNICY OD", f"{since:%H:%M}"), ("WYSTĄPIEŃ W KADENCJI", str(sp.get("value") or 0))]

    def plan_scene(clock, t, length, slot):
        """Harmonogram obrad: the day's planned slots, nine a page, the one the sitting is in by the
        plan (moved by the delay) lit, those behind it dimmed, those ahead with the delay."""
        late, why, now_slot = where(clock)
        naive = clock.replace(tzinfo=None)
        day = live_plan.sitting_day(naive)
        with lock:
            slots = [x for x in timetable["slots"] if live_plan.sitting_day(x["start"]) == day]
        over = late >= live_plan.OVERRUN
        rows = []
        for x in slots:
            text = plan_label(x)
            if x["vote"] and x["points"]:
                text += f" · pkt {x['points'][0]}" + (f"–{x['points'][-1]}" if len(x["points"]) > 1 else "")
            if x is now_slot:
                rows.append((f"{x['start']:%H:%M}", text, "TERAZ", "next"))
            elif x["end"] + late <= naive:
                rows.append((f"{x['start']:%H:%M}", text, "", "done"))
            else:
                rows.append((f"{x['start']:%H:%M}", text, f"+{int(late.total_seconds() // 60)} min" if over else "", "todo"))
        # from two rows before the one the sitting is at: what just passed, now, what comes next
        now_i = next((i for i, r in enumerate(rows) if r[3] == "next"), None)
        if now_i is None:   # between slots or past the last: from the first not yet passed
            now_i = next((i for i, r in enumerate(rows) if r[3] == "todo"), len(rows))
        rows = rows[max(0, min(now_i - 2, len(rows) - 9)):]
        pages = [rows[i:i + 9] for i in range(0, len(rows), 9)] or [[]]
        per = 10
        page = int(t // per) % len(pages)
        sub = f"{len(slots)} pozycji · " + (f"opóźnienie {live_plan.minutes(late)}" if over else "zgodnie z planem")
        if len(pages) > 1:
            sub += f" · strona {page + 1}/{len(pages)}"
        return overlay.list_scene("Harmonogram obrad", sub, pages[page], t, length, rows_t=t % per if len(pages) > 1 else t)

    # ---- the chamber in a break (data/seating.json, from the Chancellery's seating plan): every
    # MP's seat, coloured by club or by how they voted, lit one after another
    import math
    import live_overlay
    hall = None
    seating_path = ROOT / "data" / "seating.json"
    if seating_path.exists():
        plan = json.loads(seating_path.read_text(encoding="utf-8"))
        rows = [(s["x"], s["y"] / plan["aspect"], s["mp"]) for _, s in sorted(plan["seats"].items(), key=lambda kv: int(kv[0]))]
        club_by_mp = {m["id"]: m.get("club") or "niez." for m in load_mps(ROOT)}
        cx = sum(r[0] for r in rows) / len(rows)
        cy = max(r[1] for r in rows) + 0.04   # the rostrum, in front of the front rows
        # a sweep from the left wing to the right, and a wave from the rostrum outwards
        sweep = sorted(range(len(rows)), key=lambda i: -math.atan2(cy - rows[i][1], rows[i][0] - cx))
        wave = sorted(range(len(rows)), key=lambda i: math.hypot(rows[i][0] - cx, rows[i][1] - cy))
        hall = {"rows": rows, "club": club_by_mp, "sweep": sweep, "wave": wave}

    def stream_short(club):
        """A club's name on the stream's chamber scenes: as on the site, a few shorter still."""
        return {"Konfederacja_KP": "KKP"}.get(club) or club_short(club)

    # the chamber scene's legend lists every club: short codes
    HALL_CODE = {"Lewica": "NL", "RozwojPlus": "R+", "Konfederacja": "Konf.", "Polska2050": "PL2050", "Polska2050-TD": "PL2050",
                 "PSL-TD": "PSL", "Demokracja": "Dem.", "Konfederacja_KP": "KKP", "Centrum": "Centrum", "Razem": "Razem"}

    def clubs_hall(t, length):
        """Kluby na sali: the chamber filling club by club, from the left wing to the right, the
        clubs counted as their seats come in (the largest first in the legend, every club alike)."""
        rows, club = hall["rows"], hall["club"]
        colour = [live_overlay.club_colour(club.get(mp)) if mp in club else None for _, _, mp in rows]
        seats = [(x, y, c) for (x, y, _), c in zip(rows, colour)]
        total = {}
        for _, _, mp in rows:
            if mp in club:
                total[club[mp]] = total.get(club[mp], 0) + 1
        # every club, largest first, independents last, under short codes (4 December 2026: was the six largest
        # and "inni")
        every = sorted(total, key=lambda c: (c.startswith("niez"), -total[c]))

        def legend(p):
            lit = hall["sweep"][:round(p * len(rows))]
            n = {}
            for i in lit:
                mp = rows[i][2]
                if mp in club:
                    n[club[mp]] = n.get(club[mp], 0) + 1
            return [(live_overlay.club_colour(c), f"{HALL_CODE.get(c) or ('niez.' if c.startswith('niez') else stream_short(c))} {n.get(c, 0)}")
                    for c in every]

        return overlay.hall_scene(("clubs",), "Kluby na sali", f"{sum(total.values())} posłów · miejsca według planu sali Kancelarii Sejmu",
                                  seats, hall["sweep"], legend, t, length)

    VOTE_COLOUR = {"Y": (52, 168, 96), "N": (206, 72, 72), "A": (222, 170, 58), "X": (88, 98, 116)}

    def vote_hall(v, code, t, length):
        """Jak głosował Sejm: a vote seat by seat ({MP id: Y/N/A/X}), in a wave from the rostrum
        outwards, the four counts rising as the seats come in."""
        rows = hall["rows"]
        seats = [(x, y, VOTE_COLOUR.get(code.get(mp, ""), None) if mp else None) for x, y, mp in rows]
        names = {"Y": "za", "N": "przeciw", "A": "wstrzymało się", "X": "nie głosowało"}

        def legend(p):
            n = {}
            for i in hall["wave"][:round(p * len(rows))]:
                c = code.get(rows[i][2])
                if c:
                    n[c] = n.get(c, 0) + 1
            return [(VOTE_COLOUR[c], f"{n.get(c, 0)} {names[c]}") for c in ("Y", "N", "A", "X")]

        ok = passed(v)
        topic = vote_topic(v)
        return overlay.hall_scene(("vote", v["sitting"], v["votingNumber"], vote_note(v)), "Jak głosował Sejm",
                                  f"Głosowanie nr {v['votingNumber']}, {v['date'][11:16]} · {topic}", seats, hall["wave"], legend, t, length,
                                  badge=("PRZYJĘTO", (40, 150, 90)) if ok else ("ODRZUCONO", (190, 60, 60)), note=vote_note(v))

    def vote_note(v, short=False):
        """The gold note beside a vote's result: what it means where it reads the other way round
        (reject_note), else who proposed the amendment or minority motion ("Zgłoszona przez: KO")."""
        note = reject_note(v, short)
        if note:
            return note
        by = proposed_by(v)
        return textwrap.shorten(by, 46 if short else 60, placeholder="…") if by else None

    def reject_note(v, short=False):
        """A motion to reject a bill reads the other way round: rejecting it keeps the bill going. So
        does a Senate amendment: the Sejm votes on rejecting it."""
        if senate_amendment(v):
            return "Przyjęcie = odrzucenie poprawki Senatu" if passed(v) else "Odrzucenie = przyjęcie poprawki Senatu"
        if "wniosek o odrzucenie" not in (v.get("topic") or "").lower():
            return None
        if passed(v):
            return "Wniosek przyjęty: projekt odrzucony"
        return "Wniosek odrzucony: projekt idzie dalej" if short else "Wniosek odrzucony: prace nad projektem trwają dalej"

    result_from = {}   # vote number -> seconds after the vote its result came on screen
    diff_from = {}     # vote number -> seconds its amendment had on screen before it
    ai_from = {}       # vote number -> seconds its AI summary had on screen before it

    def vote_result(v, t, length):
        """A vote just taken, full screen: the chamber seat by seat on the left (as in a break),
        on the right every club's votes (the largest club first, every club alike), the bars
        growing once the seats are in."""
        code, clubs = ballots[v["votingNumber"]], ballot_clubs[v["votingNumber"]]
        rows = hall["rows"]
        seats = [(x, y, VOTE_COLOUR.get(code.get(mp, ""), None) if mp else None) for x, y, mp in rows]
        names = {"Y": "za", "N": "przeciw", "A": "wstrzymało się", "X": "nie głosowało"}
        per = {}
        for mp, c in code.items():
            per.setdefault(clubs.get(mp, "niez."), {"Y": 0, "N": 0, "A": 0, "X": 0})[c] += 1
        # every club, the largest first; the independents last
        order = sorted(per, key=lambda c: (c.startswith("niez"), -sum(per[c].values()), c))
        biggest = max(sum(per[c].values()) for c in order)

        def legend(p):
            n = {}
            for i in hall["wave"][:round(p * len(rows))]:
                c = code.get(rows[i][2])
                if c:
                    n[c] = n.get(c, 0) + 1
            return [(VOTE_COLOUR[c], f"{n.get(c, 0)} {names[c]}") for c in ("Y", "N", "A", "X")]

        def side(d, t):
            q = live_overlay.clamp((t - 1.0) / 2.0)
            fb, fn = overlay.font(18, True), overlay.font(18)
            x0, xb, bw = 612, 790, 126
            cols = [962, 1003, 1044, 1084]   # the four counts, right-aligned
            top, bottom = 118, (live_overlay.CMP_BOX[3] - live_overlay.CMP_BOX[1]) - 62
            step = min(44, (bottom - top - 30) / len(order))
            half = 9 if step >= 34 else 7   # the bars a little thinner when there are many clubs
            for colour, x in zip(("Y", "N", "A", "X"), cols):
                d.rounded_rectangle((x - 14, top + 2, x - 2, top + 14), 3, fill=VOTE_COLOUR[colour] + (255,))
            for i, c in enumerate(order):
                y = top + 30 + i * step + step / 2
                label = "niezrzeszeni" if c.startswith("niez") else stream_short(c)
                d.text((x0, y), overlay.fit(label, fb, xb - x0 - 10), font=fb, fill=live_overlay.club_colour(c), anchor="lm")
                x = xb
                for k in ("Y", "N", "A", "X"):
                    w = per[c][k] / biggest * bw * q
                    if w >= 1:
                        d.rectangle((round(x), round(y - half), round(x + w), round(y + half)), fill=VOTE_COLOUR[k] + (255,))
                    x += w
                for k, cx in zip(("Y", "N", "A", "X"), cols):
                    d.text((cx, y), str(round(per[c][k] * q)), font=fn if per[c][k] else fn,
                           fill=(236, 238, 245) if per[c][k] else (110, 120, 138), anchor="rm")
            return q >= 1

        ok = passed(v)
        topic = vote_topic(v)
        return overlay.hall_scene(("result", v["sitting"], v["votingNumber"], vote_note(v)), f"Głosowanie nr {v['votingNumber']}",
                                  f"{v['date'][11:16]} · {topic}", seats, hall["wave"], legend, t, length,
                                  badge=("PRZYJĘTO", (40, 150, 90)) if ok else ("ODRZUCONO", (190, 60, 60)),
                                  area=(30, 118, 580, (live_overlay.CMP_BOX[3] - live_overlay.CMP_BOX[1]) - 70), side=side,
                                  note=vote_note(v))

    def vote_mini(v):
        """The small window of a vote's result (live_overlay.mini_vote)."""
        code = ballots[v["votingNumber"]]
        seats = [(x, y, VOTE_COLOUR.get(code.get(mp, ""), None) if mp else None) for x, y, mp in hall["rows"]]
        n = {}
        for c in code.values():
            n[c] = n.get(c, 0) + 1
        names = {"Y": "za", "N": "przeciw", "A": "wstrzymało się", "X": "nie głosowało"}
        topic = vote_topic(v)
        return overlay.mini_vote((v["sitting"], v["votingNumber"], vote_note(v, True)), f"Głosowanie nr {v['votingNumber']}",
                                 f"{v['date'][11:16]} · {topic}", seats,
                                 [(VOTE_COLOUR[c], f"{n.get(c, 0)} {names[c]}") for c in ("Y", "N", "A", "X")],
                                 ("PRZYJĘTO", (40, 150, 90)) if passed(v) else ("ODRZUCONO", (190, 60, 60)), note=vote_note(v, True))

    def agenda_scene(shown, t, length, slot):
        """Porządek obrad: the whole agenda, nine items a page, a page every 10 s, going on from
        where it stopped the time before; items voted on today marked (nobody can tell from the
        data which item is on now, so none is marked as current)."""
        done = set().union(*[vote_prints(v) for v in shown]) if shown else set()
        rows = [(it["n"], f"{it.get('kind', '')} {it.get('rest', '')}".strip(),
                 "głosowano" if done & set(it.get("prints") or []) else "",
                 "done" if done & set(it.get("prints") or []) else "todo") for it in planned]
        pages = [rows[i:i + 9] for i in range(0, len(rows), 9)] or [[]]
        if agenda_turn["slot"] != slot:   # a new turn on screen: the page after the last one shown
            agenda_turn.update(slot=slot, start=agenda_turn.get("next", 0))
        per = 10
        page = (agenda_turn["start"] + int(t // per)) % len(pages)
        agenda_turn["next"] = page + 1
        sub = f"{len(planned)} punktów · {sum(1 for r in rows if r[3] == 'done')} z głosowaniami dziś"
        if len(pages) > 1:
            sub += f" · strona {page + 1}/{len(pages)}"
        return overlay.list_scene("Porządek obrad", sub, pages[page], t, length, rows_t=t % per if len(pages) > 1 else t)

    def words_scene(card, t, length):
        """Najczęściej padające słowa: the chamber's most said words, how many times each."""
        rows = [(f"{i}.", word, f"{count:,} razy".replace(",", " "), "todo") for i, (word, count) in enumerate(card["rows"][:9], 1)]
        return overlay.list_scene(card["title"], card["sub"], rows, t, length)

    def votes_scene(shown, t, length):
        """Głosowania: today's latest, with what was decided, and the day's count."""
        today = [v for v in shown if v["date"][:10] == shown[-1]["date"][:10]]
        rows = []
        for v in reversed(today[-9:]):
            text = short_topic(re.sub(r"^\s*Pkt\.?\s*\d+\.?\s*", "", v.get("topic") or v.get("title") or ""))
            # "Poprawka nr 28 – Zgłoszona przez: KO"
            text = re.sub(r"^(poprawk[ai]|wniosek mniejszości|wnioski mniejszości)\s+(?!nr\b)(\d)", r"\1 nr \2", text)
            text = text[:1].upper() + text[1:]
            by = proposed_by(v)
            if by:
                text = f"{text} – {by}"
            ok = passed(v)
            rows.append((f"nr {v['votingNumber']}", text, f"{'PRZYJĘTO' if ok else 'ODRZUCONO'} {v['yes']}/{v['no']}/{v['abstain']}",
                         "adopted" if ok else "rejected"))
        n_ok = sum(1 for v in today if passed(v))
        return overlay.list_scene("Głosowania", f"dziś {len(today)} · przyjęto {n_ok}, odrzucono {len(today) - n_ok}", rows, t, length)

    music = {"on": False, "gain": 0.0, "pos": 0}
    PER = RATE // FPS * 4   # bytes of music a picture: two channels, 16 bit

    def music_chunk():
        """The music for one picture: the track (looping) while a break is on screen, faded in and
        out, silence otherwise; the credit on screen while it can be heard."""
        step = 1 / (MUSIC_FADE * FPS)
        music["gain"] = min(1.0, music["gain"] + step) if music["on"] else max(0.0, music["gain"] - step)
        if music["gain"] <= 0:
            music["pos"] = 0   # the next break starts the tune from the top
            return bytes(PER)
        a = music["pos"]
        chunk = pcm[a:a + PER]
        if len(chunk) < PER:
            chunk += pcm[:PER - len(chunk)]
        music["pos"] = (a + PER) % len(pcm)
        samples = array.array("h", chunk)
        k = music["gain"] * MUSIC_GAIN
        return array.array("h", (int(x * k) for x in samples)).tobytes()

    def frame(clock):
        """The overlay for the picture at `clock`."""
        if transcript:
            follow_transcript(clock)
        with lock:
            shown = [v for v in votes if warsaw(v["date"]) <= clock]
            nxt = next((v for v in votes if warsaw(v["date"]) > clock), None)
            # a speaker recognised ahead: theirs once the picture reaches the moment they began
            changed = False
            while pending and pending[0][0] <= clock:
                speaker.update(pending.pop(0)[1])
                changed = True
            while pending_chair and pending_chair[0][0] <= clock:
                got = pending_chair.pop(0)[1]
                chair_now.update(text=got["text"], mp=got.get("mp"))
                changed = True
            on_break = next((b for b in breaks if b[0] <= clock and (b[1] is None or clock < b[1])), None)
        if changed:
            save_state()
        # a break: comparisons over the hall, nothing else (not within BREAK_NO_VOTE of a vote)
        since_vote = (clock - warsaw(shown[-1]["date"])).total_seconds() if shown else 1e9
        music["on"] = bool(on_break and (compares or mp_pool) and since_vote > BREAK_NO_VOTE)
        if music["on"]:
            since = (clock - on_break[0]).total_seconds()
            slot, into = int(since // CMP_SECONDS), since % CMP_SECONDS
            length = CMP_SECONDS
            if on_break[1]:   # the break's end is known ahead: the last one leaves in time
                length = min(CMP_SECONDS, (on_break[1] - on_break[0]).total_seconds() - slot * CMP_SECONDS)
            # in turn: the agenda, a comparison, the clubs in the chamber, today's votes, a comparison,
            # the latest vote seat by seat, two comparisons, a word about the site
            hhmm = f"{clock:%H:%M}"
            kind = slot % 9
            if hall and shown:
                want_ballots.add(shown[-1]["votingNumber"])
            if kind == 8 and promos and (slot // 9) % 2 == 0:
                scene = league_scene(into, length)
                if scene:
                    return overlay.frame_scene(scene, hhmm)
            if kind == 8 and promos:
                return overlay.frame_scene(overlay.promo_scene(promos[(slot // 9) % len(promos)], into, length), hhmm)
            if kind == 0 and timetable["slots"] and (slot // 9) % 2 == 0:
                return overlay.frame_scene(plan_scene(clock, into, length, slot), hhmm)
            if kind == 0 and planned:
                return overlay.frame_scene(agenda_scene(shown, into, length, slot), hhmm)
            if kind == 2 and hall:
                return overlay.frame_scene(clubs_hall(into, length), hhmm)
            if kind == 3 and shown:
                return overlay.frame_scene(votes_scene(shown, into, length), hhmm)
            if kind == 5 and hall and shown and ballots.get(shown[-1]["votingNumber"]):
                return overlay.frame_scene(vote_hall(shown[-1], ballots[shown[-1]["votingNumber"]], into, length), hhmm)
            if kind in (1, 6) and promos:
                # chosen once for the whole slot (the timer would hide it after its first frame)
                if slot not in break_best:
                    break_best[slot] = best_due("screen", clock.timestamp())
                best = break_best[slot]
                if best:
                    rows = [(f"{i}.", f"{r['name']} · {r['club']}", r["value"], "todo") for i, r in enumerate(best[1][:9], 1)]
                    return overlay.frame_scene(overlay.list_scene(best[0], "punkty w grze · sejmomat.pl/fantasy", rows, into, length), hhmm)
            if kind == 7 and word_lists and (slot // 9) % 2 == 1:
                return overlay.frame_scene(words_scene(word_lists[(slot // 18) % len(word_lists)], into, length), hhmm)
            c = break_compare((on_break[0], slot))
            if c:
                return overlay.frame_scene(overlay.compare(c, into, length), hhmm)
        # votes full screen: what an amendment changes, before its vote (the Marshal reads it out
        # then; live the vote is known some 40 s before the picture reaches it), then every vote's
        # result, then that result in a small window (below)
        decisive = lambda v: bool(v.get("yes") or v.get("no"))   # noqa: E731 - not a quorum check
        whole = lambda v: "nad całością" in (v.get("topic") or "").lower()   # noqa: E731 - the vote on the whole bill
        hhmm = f"{clock:%H:%M}"
        if shown and hall and decisive(shown[-1]):
            want_ballots.add(shown[-1]["votingNumber"])
        if nxt and hall:
            want_ballots.add(nxt["votingNumber"])
        if shown and hall and decisive(shown[-1]) and since_vote < 2 * RESULT_SECONDS:
            v = shown[-1]
            num = v["votingNumber"]
            # the result from when its ballots are in (a few seconds after the vote at most)
            if num in ballot_clubs and since_vote < RESULT_SECONDS:
                result_from.setdefault(num, since_vote)
            start = result_from.get(num)
            if start is not None and since_vote - start < RESULT_SECONDS:
                t = since_vote - start
                to_next = (warsaw(nxt["date"]) - clock).total_seconds() if nxt else 1e9
                amend_next = not whole(v) and nxt and decisive(nxt) and diff_panel(nxt, FULL_WIDTH, FULL_LINES)[1] and to_next < RESULT_SECONDS - t + PAGE_CYCLE
                if not amend_next and t > RESULT_SECONDS - SHRINK:
                    # nothing more full screen: the result shrinks into its small window
                    img, _, _ = vote_result(v, RESULT_SECONDS - SHRINK - 0.01, RESULT_SECONDS + 1)
                    k = live_overlay.ease_in(live_overlay.clamp((t - (RESULT_SECONDS - SHRINK)) / SHRINK))
                    box = [a + (b - a) * k for a, b in zip(live_overlay.CMP_BOX, live_overlay.MINI_BOX)]
                    small = img.resize((round(box[2] - box[0]), round(box[3] - box[1])), Image.BILINEAR)
                    return overlay.frame_scene((small, round(box[0]), round(box[1])), hhmm, "GŁOSOWANIE")
                return overlay.frame_scene(vote_result(v, t, RESULT_SECONDS), hhmm, "GŁOSOWANIE")
        if nxt and hall and decisive(nxt):
            # the next vote on an amendment: its pages full screen, ending as the vote is taken
            to_go = (warsaw(nxt["date"]) - clock).total_seconds()
            head, pages, src, who = diff_panel(nxt, FULL_WIDTH, FULL_LINES) if to_go < PAGE_CYCLE + RESULT_SECONDS else ("", [], None, None)
            if pages:
                num = nxt["votingNumber"]
                # the time it has: from the latest result's end (or when the vote is first known) to the vote
                prev_end = 0
                if shown and decisive(shown[-1]) and shown[-1]["votingNumber"] in result_from:
                    prev_end = RESULT_SECONDS + result_from[shown[-1]["votingNumber"]] - since_vote   # seconds from now
                    if whole(shown[-1]):   # the hall reacting to a bill passed or not: a moment on the picture
                        prev_end += REACTION
                window = diff_from.setdefault(num, min(PAGE_CYCLE, to_go - max(0, prev_end)))
                begun = window - to_go
                if window >= PAGE_MIN - 1 and 0 <= begun < window:
                    each = window / min(len(pages), max(1, int(window // PAGE_MIN)))
                    shown_pages = pages[:max(1, int(window // each))]
                    page = min(int(begun // each), len(shown_pages) - 1)
                    # which bill, where to read it all, then the vote: the bill's name cut to leave the rest whole
                    rest = (f" · całość: sejmomat.pl/{src}" if src else "") + f" · głosowanie nr {num} za chwilę" \
                        + (f" · strona {page + 1}/{len(pages)}" if len(pages) > 1 else "")
                    sub = shorten(live_chat.item(nxt), SUB_CHARS - len(rest)) + rest
                    return overlay.frame_scene(overlay.text_scene(("diff", num, page), head, sub, shown_pages[page],
                                                                  begun - page * each, each,
                                                                  fade=(page == 0, False)), hhmm, "GŁOSOWANIE")
            # no amendment to show: before a bill's first vote in a run and its vote on the whole, its
            # AI summary (tools/live_ai.py), in the same window
            got = summaries.get(vote_prints(nxt)) if not pages and to_go < AI_CYCLE + RESULT_SECONDS else None
            before = next((v for v in reversed(shown) if decisive(v)), None)
            if got and (whole(nxt) or not before or summaries.root_of(vote_prints(before)) != got[0]):
                root, entry = got
                num = nxt["votingNumber"]
                prev_end = 0
                if before and before is shown[-1] and num != before["votingNumber"] and before["votingNumber"] in result_from:
                    prev_end = RESULT_SECONDS + result_from[before["votingNumber"]] - since_vote
                    if whole(before):
                        prev_end += REACTION
                window = ai_from.setdefault(num, min(AI_CYCLE, to_go - max(0, prev_end)))
                begun = window - to_go
                ai_pages = live_ai.pages(entry, FULL_WIDTH, FULL_LINES)
                if window >= PAGE_MIN - 1 and 0 <= begun < window:
                    each = window / min(len(ai_pages), max(1, int(window // PAGE_MIN)))
                    shown_pages = ai_pages[:max(1, int(window // each))]
                    page = min(int(begun // each), len(shown_pages) - 1)
                    rest = f" · całość: sejmomat.pl/{root} · głosowanie nr {num} za chwilę" \
                        + (f" · strona {page + 1}/{len(shown_pages)}" if len(shown_pages) > 1 else "")
                    sub = shorten(live_chat.item(nxt), SUB_CHARS - len(rest)) + rest
                    return overlay.frame_scene(overlay.text_scene(("ai", num, page), "O czym jest projekt", sub, shown_pages[page],
                                                                  begun - page * each, each, badge=("STRESZCZENIE AI", AI_BADGE),
                                                                  fade=(page == 0, False)), hhmm, "GŁOSOWANIE")
        item, topic, vote = captions(shown, tags, title)
        recent = shown and (clock - warsaw(shown[-1]["date"])).total_seconds() < QUIET
        chip = note = None
        card_spec = card_time = None   # the speaker card (Overlay.speaker_base) and its timer, when someone has the floor
        point_spec = None              # or, nobody having it, the item's card (Overlay.point_base)
        if shown and not recent:
            # a debate or a break: the vote below is an earlier one
            vote = f"Ostatnie głosowanie ({shown[-1]['date'][11:16]}): {vote.replace('Głosowanie ', '')}"
        sp, sp_at = speaker["card"], speaker["at"]
        speaking = bool(sp) and 0 <= (clock - speaker["at"]).total_seconds() < SPEAKER_BAR and not (speaker["until"] and clock > speaker["until"])
        # the board in the hall as a backup: its speaker when the caption has named nobody, or when
        # someone else took the floor after the one the caption named (a caption missed, or still to
        # come); once the caption names them, the caption's (with the card) is shown again
        got = board_speaker(clock)
        if got:
            b_card, b_since, b_who = got
            caption_who = speaker["mp"] or (sp or {}).get("name")
            if not speaking or (b_who != caption_who and b_since > speaker["at"] + timedelta(seconds=5)):
                sp, sp_at, speaking = b_card, b_since, True
                if board.get("shown") != (b_who, b_since):
                    board["shown"] = (b_who, b_since)
                    print(f"{clock:%H:%M:%S} pasek: mówca z tablicy, {b_card['name']}", flush=True)
        # in a block of votes, someone named after the latest one has the floor (a formal motion,
        # a question before the vote): they are shown, until the next vote
        floor = bool(recent) and speaking and sp_at > warsaw(shown[-1]["date"])
        if not recent or floor:
            # no votes going on, or a speaker between them: the bar names who is speaking, and
            # the item the sitting is at by the plan (nothing in the data says which it is)
            late, why, now_slot = where(clock)
            over = ""
            if late >= live_plan.OVERRUN:
                over = f"opóźnienie {live_plan.minutes(late)}" + (", głosowania jeszcze się nie zaczęły" if why == "czeka" else "")
            if speaking:
                # someone has the floor: the speaker card (Overlay.speaker_base) with its timer; the old bar's
                # lines below are still set, for a past day's replay and anything that reads them
                card_spec = {"name": sp["name"], "club": sp.get("club"), "note": None if sp.get("custom") else sp.get("now"),
                             "role": sp.get("role") if (sp.get("gov") or not sp.get("custom")) else None,
                             "mp": sp.get("mp") if not sp.get("custom") else None, "facts": card_facts(sp, sp_at),
                             "band": card_band(now_slot, over, clock), "chair": card_chair()}
                card_time = speaking_time(clock, sp.get("mp") if not sp.get("custom") else sp["name"], sp_at)
            if speaking and sp.get("custom"):
                # named by hand from the chat ("!mowca minister X"), or from the board: as written, no figures
                item, chip, note = (sp["name"], sp.get("club"), None) if sp.get("gov") else (f"Na mównicy · {sp['name']}", None, None)
                topic = f"na mównicy od {sp_at:%H:%M}"
                if sp.get("board_role"):   # from the board: what they are ("Sekretarz Stanu w Ministerstwie …")
                    topic = f"{sp['board_role']} · {topic}"
                if now_slot:
                    vote = plan_line(now_slot, over, clock)
            elif speaking:
                item, chip, note = sp["name"], sp["club"], sp.get("now")
                # the constituency, since when, how many speeches (the figures are on the card)
                topic = (f"{sp['district'] + ' · ' if sp.get('district') else ''}na mównicy od {sp_at:%H:%M} · "
                         f"{sp['value']} wystąpień w kadencji")
                if now_slot:
                    # the item, now and then the plan's word and the delay (plan_line)
                    vote = plan_line(now_slot, over, clock)
            if not speaking:
                # nobody has the floor: the item's card, the speaker card's sibling
                point_facts = []
                if now_slot and now_slot.get("prints") and not now_slot["vote"]:
                    point_facts.append(("DRUK", str(now_slot["prints"][0])))
                point_facts.append(("HARMONOGRAM", over[:1].upper() + over[1:] if over else "zgodnie z planem"))
                if shown:
                    point_facts.append(("OSTATNIE GŁOSOWANIE", f"{shown[-1]['date'][11:16]} · nr {shown[-1]['votingNumber']}"))
                tag, ttl = point_head(now_slot) if now_slot else ("OBRADY", title)
                point_spec = {"tag": tag, "title": ttl, "facts": point_facts, "chair": card_chair()}
            if speaking:
                pass   # the speaker card above; the old bar's lines are set in the branches before
            elif now_slot:
                lab = plan_label(now_slot)
                head, _, rest = lab.partition(" · ")
                if now_slot.get("board"):   # the board's word: no "wg planu"
                    item = lab
                else:
                    item = f"{head} wg planu · {rest}" if rest else f"Wg planu · {head}"
                topic = (f"Harmonogram: {over}" if over else "Mówca pojawi się tu, gdy transmisja go przedstawi")
            else:
                item, topic = title, (f"Harmonogram: {over}" if over else "Mówca pojawi się tu, gdy transmisja go przedstawi")
        panel = card = mini = None
        if recent and not floor and hall and shown[-1]["votingNumber"] in ballot_clubs and decisive(shown[-1]):
            # the picture back after the vote's full screen: its result in a small window, bottom right
            v = shown[-1]
            num = v["votingNumber"]
            img = vote_mini(v)
            x, y = live_overlay.MINI_BOX[:2]
            mini = (img, x, y)
        elif recent and not floor:
            # votes going on: no cards; with the chamber, amendments are full screen before their vote
            head, pages, _, who = diff_panel(shown[-1]) if not hall else ("", [], None, None)
            if pages:
                each = max(PAGE_MIN, min(PAGE_SECONDS, PAGE_CYCLE / len(pages)))
                page = int((clock - warsaw(shown[-1]["date"])).total_seconds() // each) % len(pages)
                panel = (f"{head} · {page + 1}/{len(pages)}" if len(pages) > 1 else head, pages[page])
        else:
            ts = clock.timestamp()
            # a speaker who has just come to the rostrum: their card, but only once the card on
            # screen has gone (the bar names them at once)
            # someone from outside the Sejm read off the caption (gov_card) or a name typed in: the bar
            # alone, no card (drawn as one, it took the stream down on 17 November 2026)
            due = speaker["card"] if speaker["card"] and speaker["card"].get("kind") else None
            if due and showing["speaker"] != speaker["at"]:
                showing.update(speaker=speaker["at"], start=max(speaker["at"].timestamp(), showing["until"]))
            since = ts - showing["start"] if showing["speaker"] else -1
            if due and 0 <= since < SPEAKER_SECONDS:
                # the speaker is introduced on their own card, widened (intro below), not in a pop-up; the
                # window is kept so the other cards wait for it as they waited for the pop-up
                card = None
            elif facts and not floor:
                # a debate, a break: a fun-fact card, one every FACT_EVERY seconds for FACT_SECONDS;
                # one whose turn comes while the speaker's card is up is left out, not cut short
                slot, into = int((ts - first) // every), (ts - first) % every
                begun = ts - into
                if not (showing["speaker"] and showing["start"] <= begun < showing["start"] + SPEAKER_SECONDS):
                    c = pick(slot, clock)
                    if c.get("kind") == "region":   # five MPs a page, five seconds a page
                        length = min(max(10, 5 * -(-len(c["rows"]) // 5)), 30, every - 1)
                    else:
                        length = min({"top5": TOP_SECONDS, "ai": AI_SECONDS}.get(c.get("kind"), FACT_SECONDS), every - 1)
                    if into < length:
                        card = overlay.card(c, into, length)
                        showing["until"] = begun + length
        role = sp.get("role") if speaking and sp and (sp.get("gov") or not sp.get("custom")) else None
        # a new speaker's introduction: for SPEAKER_SECONDS the card widens across the picture (INTRO_ANIM to
        # open and to fold) with the figures the pop-up gave beside the name; nothing else pops up over it
        if card_spec and sp and sp.get("stats") and sp_at:
            t = clock.timestamp() - sp_at.timestamp()
            if 0 <= t < SPEAKER_SECONDS:
                k = max(0.0, min(1.0, t / INTRO_ANIM, (SPEAKER_SECONDS - t) / INTRO_ANIM))
                e = 1 - (1 - k) ** 3
                step = (live_overlay.CARD_WIDE - live_overlay.CARD_W) / INTRO_STEPS
                card_spec["width"] = live_overlay.CARD_W + round(round(e * INTRO_STEPS) * step)
                if k >= 1:
                    card_spec["extra"] = [(lab.upper(), val) for lab, val in sp["stats"]
                                          if not (lab == "zmiany klubu" and str(val) == "0")]
                card = None
            # then, for an MP who took up a seat during the term, whose seat it was ("Mandat po"), and for a
            # club changer their path, each as the next pop-up (fetched meanwhile, once per MP)
            after = SPEAKER_SECONDS
            if sp.get("mp"):
                seat = seat_card(sp["mp"], sp["name"])
                if seat:
                    if after <= t < after + PATH_SECONDS:
                        card = overlay.card(seat, t - after, PATH_SECONDS)
                    after += PATH_SECONDS
            switches = next((int(v) for lab, v in sp["stats"] if lab == "zmiany klubu" and str(v).isdigit()), 0)
            if switches and sp.get("mp"):
                path = club_path(sp["mp"], sp["name"])
                if path and after <= t < after + PATH_SECONDS:
                    card = overlay.card(path, t - after, PATH_SECONDS)
        lineup = lineup_now(clock) if (not recent or floor) and not panel and not mini else None
        return overlay.frame(item, topic, vote, panel, card, chip, note, clock=f"{clock:%H:%M}", chair=chair_now["text"], mini=mini, role=role,
                             lineup=lineup, speaker=card_spec, timer=card_time, point=point_spec)

    if args.fast and args.out in ("preview", "rtmp"):
        sys.exit("--fast is for a file.")
    # the break music: the track decoded once, then fed to ffmpeg through a named pipe, a frame's worth
    # of samples for each picture (silence between breaks), faded in and out (MUSIC_FADE)
    pcm, music_pipe, music_stop = b"", None, threading.Event()
    if MUSIC != "off" and Path(MUSIC).exists():
        pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", MUSIC, "-f", "s16le", "-ar", str(RATE), "-ac", "2", "-"],
                             capture_output=True).stdout
        if pcm:
            music_pipe = work / "music.pcm"
            os.mkfifo(music_pipe)
            print(f"muzyka w przerwach: {Path(MUSIC).name}, {len(pcm) / (4 * RATE):.0f} s", flush=True)

            def feed():
                # written as fast as ffmpeg takes it, not a picture's worth after each picture: live,
                # ffmpeg reads the hall's sound a segment ahead and wants the music as far, and waited
                # for it while the script waited for ffmpeg to take a picture (6 November 2026)
                with open(music_pipe, "wb") as f:   # opens once ffmpeg reads it
                    while not music_stop.is_set():
                        try:
                            f.write(music_chunk())
                        except (BrokenPipeError, OSError):
                            return
            threading.Thread(target=feed, daemon=True).start()
    cmd, preview = ffmpeg_command(src, args.out, snapshot if recogniser and not ahead else None, args.fast,
                                  str(music_pipe) if music_pipe else None)
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE if preview else None)
    if music_pipe:
        # ffmpeg refusing the music's part (an older version, a missing filter) must not take the stream
        # down: if it has ended within a few seconds, it starts again without music
        time.sleep(4)
        if proc.poll() is not None:
            print("muzyka: ffmpeg jej nie przyjął, transmisja bez muzyki", file=sys.stderr, flush=True)
            music_stop.set()
            music_pipe = None
            cmd, preview = ffmpeg_command(src, args.out, snapshot if recogniser and not ahead else None, args.fast, None)
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE if preview else None)
    reader = subprocess.Popen(snapshot_command(ahead, snapshot), stdin=subprocess.DEVNULL) if ahead else None
    board_reader = subprocess.Popen(board_command(board_src, work / "board-%d.png"), stdin=subprocess.DEVNULL) if board_src else None
    # on air: the site hears of it every LIVE_EVERY seconds (a live sitting always; a replay with --announce)
    stopped = threading.Event()
    on_air = args.out == "rtmp" and bool(LIVE_KEY) and (not args.at or args.announce)
    shown_title = f"Retransmisja: {title}" if args.at else title

    def keep_announcing():
        told = False
        while not stopped.wait(0 if not told else LIVE_EVERY):
            try:
                ok = announce(True, shown_title)
                if not told:
                    print(f"strona: transmisja zgłoszona ({'przyjęta' if ok else 'odrzucona'})", flush=True)
                told = True
            except Exception as e:
                if not told:
                    print(f"strona: nie udało się zgłosić transmisji: {e}", file=sys.stderr, flush=True)
                told = True
    if on_air:
        threading.Thread(target=keep_announcing, daemon=True).start()
    # the votes into the stream's chat as the picture reaches them (live_chat.py), when on air
    # with the channel's YouTube login set
    chat = None
    if args.out == "rtmp" and (not args.at or args.announce or args.chat) and live_chat.configured() and not args.no_chat:
        def votes_now():
            with lock:
                return list(votes)
        chat = live_chat.VoteChat(lambda: now["clock"], votes_now, start, short_topic).start()
        print("czat: linki do głosowań włączone", flush=True)
        # back after a restart (this sitting, stopped minutes ago): the chat told
        try:
            run = json.loads(RUN_FILE.read_text(encoding="utf-8"))
            if run.get("sitting") == n and time.time() - run.get("stopped", 0) < 900:
                chat.post(BACK_NOTICE)
        except (OSError, ValueError):
            pass

        def plan_message(asked=False):
            """The item on by the plan with its print's page on the site (sejmomat.pl/3278 leads
            to druk/3278.html); the name shortened, never the link (YouTube's 200 characters).
            None when there is nothing to link to, unless asked ("!punkt"): then what is on."""
            late, why, slot_now = where(now["clock"])
            if slot_now and not slot_now["vote"] and slot_now.get("prints"):
                p = slot_now["prints"][0]
                tail = f" (druk nr {p}): {live_chat.SITE}/{p}"
                head = "Teraz wg harmonogramu: "
                name = textwrap.shorten(plan_label(slot_now, druk=False), live_chat.MAX_LEN - len(head) - len(tail), placeholder="…")
                return head + name + tail
            if not asked:
                return None
            if slot_now and slot_now["vote"]:
                return f"Teraz wg harmonogramu: głosowania. Wyniki na bieżąco: {live_chat.SITE}/glosowanie-na-zywo.html"
            if slot_now:
                return f"Teraz wg harmonogramu: {plan_label(slot_now, druk=False)}"
            return "Harmonogram nie przewiduje teraz żadnego punktu."

        # every PLAN_LINK_EVERY seconds the item on by the plan, for viewers who come in during a
        # debate; and on "!punkt" in the chat
        def plan_links():
            while True:
                time.sleep(PLAN_LINK_EVERY)
                try:
                    text = plan_message()
                    if text:
                        chat.post(text)
                except Exception as e:
                    print(f"czat: punkt nie wysłany ({e})", file=sys.stderr, flush=True)
        if not args.at:
            threading.Thread(target=plan_links, daemon=True).start()
            def punkt(m):
                """"!punkt": the item on by the plan; "!punkt 12" from the channel or its moderators: the
                plan moved so that item 12 starts at the picture's moment of the message."""
                words = ((m.get("snippet") or {}).get("displayMessage") or "").split()
                if len(words) > 1 and live_chat.VoteChat.is_admin(m):
                    n_asked = re.sub(r"\D", "", words[1])
                    at = picture_time(m)
                    naive = at.replace(tzinfo=None)
                    with lock:
                        slots = timetable["slots"]
                    found = [x for x in slots if n_asked and int(n_asked) in x["points"] and not x["vote"]]
                    if not found:
                        return f"Harmonogram: nie ma punktu {words[1]}."
                    today = [x for x in found if live_plan.sitting_day(x["start"]) == live_plan.sitting_day(naive)]
                    x = (today or found)[0]
                    timetable["manual"] = (naive, naive - x["start"])
                    print(f"{at:%H:%M} harmonogram ręcznie: {plan_label(x)}", flush=True)
                    return f"Harmonogram poprawiony: teraz {plan_label(x)}"
                return plan_message(asked=True)
            chat.command("!punkt", punkt)

            def delay_message(m):
                """"!opoznienie": how late the sitting runs against its planned timetable, the item it
                is at by the plan, and the sitting's agenda on the site."""
                with lock:
                    have = bool(timetable["slots"])
                link = f"Harmonogram: {live_chat.SITE}/harmonogram-obrad.html"
                if not have:
                    return f"Nie ma harmonogramu tego posiedzenia. {link}"
                late, why, slot_now = where(now["clock"])
                if late >= live_plan.OVERRUN:
                    head = f"Obrady są opóźnione o {live_plan.minutes(late)[4:]} względem harmonogramu" + (
                        " (głosowania jeszcze się nie zaczęły)" if why == "czeka" else "")
                elif late <= -live_plan.OVERRUN:
                    head = f"Obrady wyprzedzają harmonogram o {live_plan.minutes(-late)[4:]}"
                else:
                    head = "Obrady idą zgodnie z harmonogramem"
                tail = f". {link}"
                if slot_now:
                    room = live_chat.MAX_LEN - len(head) - len(tail) - len(". Teraz: ")
                    head += ". Teraz: " + textwrap.shorten(plan_label(slot_now, druk=False), max(20, room), placeholder="…")
                return head + tail
            chat.command("!opoznienie", delay_message)
            chat.command("!opóźnienie", delay_message)

            def moved(m, forward):
                """"!nowypunkt" / "!poprzednipunkt" from the channel or its moderators: the plan moved
                by hand, at the picture's moment when the message was written (the chat is read once a
                minute, the picture is behind live); the reply names the item now on."""
                try:
                    sent = datetime.fromisoformat(((m.get("snippet") or {}).get("publishedAt") or "").replace("Z", "+00:00"))
                    at = now["clock"] - (datetime.now(WARSAW) - sent.astimezone(WARSAW))
                except ValueError:
                    at = now["clock"]
                late, why, _ = where(at)
                with lock:
                    slots = timetable["slots"]
                new_late, slot = live_plan.step(slots, at.replace(tzinfo=None), late, forward)
                if slot is None:
                    return "Harmonogram: nie ma " + ("następnego" if forward else "poprzedniego") + " punktu."
                timetable["manual"] = (at.replace(tzinfo=None), new_late)
                print(f"{at:%H:%M} harmonogram ręcznie: {plan_label(slot)} (opóźnienie {int(new_late.total_seconds() // 60)} min)", flush=True)
                return f"Harmonogram poprawiony: teraz {plan_label(slot)}"
            chat.command("!nowypunkt", lambda m: moved(m, True), admin=True)
            chat.command("!poprzednipunkt", lambda m: moved(m, False), admin=True)

            def picture_time(m):
                """The picture's moment when a chat message was written (the chat is read once a
                minute, the picture is behind live)."""
                try:
                    sent = datetime.fromisoformat(((m.get("snippet") or {}).get("publishedAt") or "").replace("Z", "+00:00"))
                    return now["clock"] - (datetime.now(WARSAW) - sent.astimezone(WARSAW))
                except ValueError:
                    return now["clock"]

            mp_list = load_mps(ROOT)

            def named(m):
                """"!mowca Imię Nazwisko": the MP every word typed matches (one only) becomes the speaker,
                as if the broadcast's caption had named them; anything else ("!mowca minister X") is
                shown as written. From the picture's moment of the message on, until the next speaker."""
                text = " ".join(((m.get("snippet") or {}).get("displayMessage") or "").split()[1:]).strip()
                if not text:
                    return "Mówca: wpisz !mowca Imię Nazwisko albo np. !mowca minister finansów"
                at = picture_time(m)
                words = fold_name(text).split()
                found = [x for x in mp_list if x.get("active", True) and all(w in fold_name(x["name"]).split() for w in words)]
                gov = [g for g in gov_entries if all(w in fold_name(g["name"]).split() for w in words)] if not found else []
                with lock:
                    if len(found) == 1:
                        speaker.update(mp=found[0]["id"], at=at, until=None, card=speaker_card(found[0]))
                        shown_as = found[0]["name"]
                    elif len(gov) == 1:
                        speaker.update(mp=None, at=at, until=None, card=gov_card(gov[0]))
                        showing.update(speaker=at, start=at.timestamp() - SPEAKER_SECONDS)   # the bar only
                        shown_as = f"{gov[0]['name']} ({gov[0]['gov']})"
                    else:
                        speaker.update(mp=None, at=at, until=None, card={"custom": True, "name": text, "club": None})
                        showing.update(speaker=at, start=at.timestamp() - SPEAKER_SECONDS)   # no card for a name typed in
                        shown_as = text
                save_state()
                print(f"{at:%H:%M} mówca ręcznie: {shown_as}", flush=True)
                return f"Mówca: {shown_as}"
            chat.command("!mowca", named, admin=True)

            def chair_named(m):
                """"!marszalek [wicemarszałek] Imię Nazwisko": who runs the sitting, as if their caption
                had been read: the Presidium first (Bosak is Krzysztof), then any MP every word matches
                (one only); anything else shown as written. "wicemarszałek" / "marszałek" before the
                name gives the role on the bar."""
                text = " ".join(((m.get("snippet") or {}).get("displayMessage") or "").split()[1:]).strip()
                if not text:
                    return "Prowadzący: wpisz !marszalek Imię Nazwisko (np. !marszalek wicemarszałek Bosak)"
                at = picture_time(m)
                words = fold_name(text).split()
                role = None
                if words and words[0] in ("wicemarszalek", "marszalek"):
                    role = "wicemarszałek" if words[0].startswith("wice") else "marszałek"
                    words, text = words[1:], " ".join(text.split()[1:])
                fits = lambda x: words and all(w in fold_name(x["name"]).split() for w in words)   # noqa: E731
                active = [x for x in mp_list if x.get("active", True)]
                found = [x for x in active if x["name"] in PRESIDIUM and fits(x)]
                if len(found) != 1:
                    found = [x for x in active if fits(x)]
                lead = f"Obrady prowadzi: {role} " if role else "Obrady prowadzi: "
                with lock:
                    if len(found) == 1:
                        x = found[0]
                        club = CHAIR_CLUB.get(x.get("club"), club_short(x.get("club") or ""))
                        pending_chair.append((at, {"mp": x["id"], "text": f"{lead}{x['name']} · {club}"}))
                        chair["mp"] = x["id"]
                        shown_as = x["name"]
                    else:
                        pending_chair.append((at, {"mp": None, "text": f"{lead}{text}"}))
                        chair["mp"] = None
                        shown_as = text
                    pending_chair.sort(key=lambda x: x[0])   # captions are read ahead: theirs may be queued later
                print(f"{at:%H:%M} prowadzący ręcznie: {shown_as}", flush=True)
                return f"Prowadzący: {shown_as}"
            chat.command("!marszalek", chair_named, admin=True)
    # a live sitting: its broadcast titled "N. Posiedzenie Sejmu | Lepsza Transmisja" once on air
    if args.out == "rtmp" and not args.at and n and live_chat.configured():
        live_chat.keep_title(n, sitting_day(n, video_start))
    viewer = subprocess.Popen(["ffplay", "-hide_banner", "-loglevel", "warning", "-window_title", "Sejmomat", "-"],
                              stdin=proc.stdout) if preview else None
    # a restart (systemctl restart / stop: SIGTERM): RESTART_BANNER seconds of a banner in the picture,
    # the chat told at once, then the loop ends as it would at the day's end
    restarting = {"at": None}

    def on_term(signum, frame_):
        """Only marks the restart: a signal handler runs in the main loop's place, so anything slow
        here (the Sejm's API, the chat) held the loop up until systemd killed it (6 November 2026);
        that is done in a thread."""
        if restarting["at"]:
            return
        restarting["at"] = time.monotonic()
        threading.Thread(target=announce_restart, daemon=True).start()

    def announce_restart():
        print("restart: zatrzymuję transmisję", flush=True)
        live = args.out == "rtmp" and not args.at and not day_over(base, video_start)
        if not live:
            return
        try:
            RUN_FILE.parent.mkdir(parents=True, exist_ok=True)
            RUN_FILE.write_text(json.dumps({"sitting": n, "stopped": time.time()}), encoding="utf-8")
        except OSError:
            pass
        if chat:
            try:
                if chat.chat.chat_id or chat.chat.find():
                    chat.chat.send(RESTART_NOTICE)
                    print(f"czat: {RESTART_NOTICE}", flush=True)
            except Exception as e:
                print(f"czat: nie wysłano ({e})", file=sys.stderr, flush=True)
    if args.out == "rtmp":
        signal.signal(signal.SIGTERM, on_term)

    try:
        # one overlay frame per video frame, each drawn for the moment of the picture it goes on;
        # ffmpeg takes them as it needs them, so this loop keeps pace with the stream by itself
        i, drawn, worst, began = 0, 0.0, 0.0, time.monotonic()
        while proc.poll() is None:
            t = i / FPS
            if args.seconds and t > args.seconds:
                break
            now["clock"] = start + timedelta(seconds=t)
            a = time.perf_counter()
            image = frame(now["clock"])
            if restarting["at"]:
                if time.monotonic() - restarting["at"] > RESTART_BANNER:
                    break
                image = overlay.banner(image, RESTART_NOTICE)
            took = time.perf_counter() - a
            drawn, worst = drawn + took, max(worst, took)
            proc.stdin.write(image)
            if music_pipe:   # the credit while the music can be heard
                overlay.credit = MUSIC_CREDIT if music["gain"] > 0 else None
            i += 1
            if i % (60 * FPS) == 0:
                # once a minute: how long the overlay takes, and whether the picture keeps up
                # with the clock (behind > 0: the stream is falling behind, video or CPU)
                behind = time.monotonic() - began - t
                print(f"{now['clock']:%H:%M:%S} overlay {drawn / (60 * FPS) * 1000:.1f} ms/frame (max {worst * 1000:.0f}),"
                      f" behind real time {behind:.0f} s", file=sys.stderr, flush=True)
                drawn = worst = 0.0
    except (KeyboardInterrupt, BrokenPipeError):
        pass
    finally:
        stopped.set()
        # the day's sitting over (the Sejm's video for the day has ended, not just a dropped
        # connection): the broadcast ended too, so the next day's starts a new one
        if args.out == "rtmp" and not args.at and live_chat.configured() and day_over(base, video_start):
            try:
                ended = live_chat.close_now()
                if ended:
                    print(f"koniec dnia obrad: transmisja zakończona ({ended})", flush=True)
            except Exception as e:
                print(f"koniec dnia obrad: transmisji nie zakończono ({e})", file=sys.stderr, flush=True)
        if on_air:
            try:   # off air: at once, not when the last report runs out
                announce(False, shown_title)
            except Exception:
                pass
        try:
            proc.stdin.close()
        except Exception:
            pass
        # the overlay has ended: ffmpeg finishes the file by itself (given time) unless it
        # also keeps the speaker snapshots going
        try:
            proc.wait(timeout=30 if not recogniser else 1)
        except subprocess.TimeoutExpired:
            pass
        for p in (viewer, proc, reader, board_reader):
            if p and p.poll() is None:
                p.terminate()
        for p in (viewer, proc, reader, board_reader):
            if p:
                try:
                    p.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    p.kill()
        shutil.rmtree(work, ignore_errors=True)

if __name__ == "__main__":
    main()
