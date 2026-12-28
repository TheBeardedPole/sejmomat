"""Bills on the next sitting's agenda that have no AI summary yet (data/ai/bills.json).

tools/discord/bot.py asks a week before a sitting and again the day before (`due`), writes the missing ones and posts
them to #zatwierdzanie-ai; nothing is published without "Opublikuj". By hand, writing nothing:

    python tools/discord/sitting_ai.py          # the next sitting: what has a summary, what lacks one

The agenda comes from the Sejm's API at that moment, the prints from data/ (fetched twice a day in the week before a
sitting, with every print on its agenda: sejmomat/fetch.py)."""
import json
import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import summarize

sys.path.insert(0, str(summarize.ROOT))

WARSAW = ZoneInfo("Europe/Warsaw")
STAGES = (7, 1)       # days before the sitting's first day
FROM_HOUR = 12        # the morning's data update is in by then
API = "https://api.sejm.gov.pl/sejm/term10/proceedings"
# what gets a summary: bills (the Senate's position on one too), the government's and the President's motions; not
# elections, MPs' immunity, commemorative resolutions, reports on the year's work
BILL = re.compile(r"projek\w+ ustaw|w sprawie ustawy|wniosk\w+ (Rady Ministrów|Prezydenta)", re.I)


def api(path=""):
    """With curl: the API drops most of Python's connections (bot.sitting_dates)."""
    run = subprocess.run(["curl", "-sf", "--max-time", "30", "--retry", "2", "-A", "sejmomat-discord/1.0", API + path],
                         capture_output=True, text=True, timeout=120)
    if run.returncode != 0:
        raise OSError(f"curl exited {run.returncode}")
    return json.loads(run.stdout)


def next_sitting(calendar, today):
    """The next sitting not begun yet, of the API's list, or None; one without a number has no agenda yet."""
    ahead = [p for p in calendar if p.get("dates") and min(p["dates"]) > today.isoformat()]
    return min(ahead, key=lambda p: min(p["dates"]), default=None)


def due(first_day, now, done):
    """The check to make now for a sitting that begins on `first_day` ("2027-01-13"): 7, 1 or None. A check missed on
    its day (the bot was off, the agenda came out late) is made on the next; `done`: the checks made already."""
    left = (date.fromisoformat(first_day) - now.date()).days
    if left < 1 or now.hour < FROM_HOUR:
        return None
    stage = next((s for s in sorted(STAGES) if left <= s), None)
    return None if stage is None or str(stage) in done else stage


def bills(html):
    """[(root print, item's text)] of the agenda's bills and motions, each once."""
    from sejmomat import agenda, store
    out = {}
    for group in agenda.parse(html)["groups"]:
        for item in group["items"]:
            if not item["prints"] or not BILL.search(item["text"]):
                continue
            # the process's first print, as the site keys its summaries (build._agendas); a print not fetched yet: its
            # number in the agenda's link
            root = next((((store.print_meta(p) or {}).get("processPrint") or [None])[0] for p in item["prints"]), None)
            if root is None:
                link = re.search(rf'nr=([\w-]+)"[^>]*>\s*{re.escape(item["prints"][0])}\b', html)
                root = link[1] if link else item["prints"][0]
            if str(root).isdigit():
                out.setdefault(str(root), item["text"])
    return list(out.items())


def split(found, have, blocked=()):
    """`bills` as {"have", "missing", "no_text"}: lists of root prints."""
    out = {"have": [], "missing": [], "no_text": []}
    for root, _text in found:
        if root in have:
            out["have"].append(root)
        elif root not in blocked:
            out["missing" if len(summarize.print_input(root)) >= summarize.MIN_CHARS else "no_text"].append(root)
    return out


def check(today=None):
    """(the next sitting, its `split`), the second None while its agenda is not out; (None, None) with none ahead."""
    sitting = next_sitting(api(), today or datetime.now(WARSAW).date())
    if not sitting or not sitting.get("number"):
        return sitting, None
    html = (api(f"/{sitting['number']}") or {}).get("agenda") or ""
    found = bills(html)
    if not found:
        return sitting, None
    ai = summarize.ROOT / "data" / "ai"
    blocked = json.loads((ai / "blocked.json").read_text(encoding="utf-8")) if (ai / "blocked.json").exists() else []
    return sitting, split(found, json.loads((ai / "bills.json").read_text(encoding="utf-8")), blocked)


if __name__ == "__main__":
    sitting, found = check()
    if not sitting:
        raise SystemExit("no sitting ahead")
    print(sitting.get("title") or sitting.get("number"), sitting["dates"])
    for kind, roots in (found or {"no agenda yet": []}).items():
        print(f"{kind} ({len(roots)}):", *roots)
