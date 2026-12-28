"""Interpellations and written questions (zapytania poselskie): who asked
whom, when, and when and whether the government answered.

Both lists come 500 to a request, so the whole term is fetched each time
(some 50 requests): replies keep arriving for old questions. Kept in
data/questions.json without the texts, which stay on the Sejm's site.
A minister has 21 days to answer; the API gives how many days a reply is
overdue (answerDelayedDays) for each recipient.
"""
import re
import unicodedata
from datetime import date

from . import api
from . import store

KINDS = {"interpellations": "int", "writtenQuestions": "zap"}   # API list, kind on the Sejm's site
PAGE = 500


def _compact(q):
    web = next((l["href"] for l in q.get("links") or [] if l.get("rel") == "web-description"), None)
    return {
        "num": q["num"], "title": q.get("title") or "",
        "from": [int(x) for x in q.get("from") or [] if str(x).isdigit()],
        "to": [r["name"] for r in q.get("recipientDetails") or []] or q.get("to") or [],
        "received": q.get("receiptDate"), "sent": q.get("sentDate"),
        "late": {r["name"]: r.get("answerDelayedDays") or 0 for r in q.get("recipientDetails") or []},
        "replies": [{"date": r.get("receiptDate"), "from": r.get("from"), "prolongation": bool(r.get("prolongation"))}
                    for r in q.get("replies") or []],
        "web": web,
    }


def fetch(period=None):
    """Both lists, whole; of a `period`, the questions received in it are kept beside those stored."""
    old, out = load(), {}
    for kind in KINDS:
        items, offset = [], 0
        while True:
            page = api.get(f"{kind}?limit={PAGE}&offset={offset}&sort_by=num") or []
            kept = [q for q in page if period is None or period.holds(q.get("receiptDate"))]
            store.write_raw(kind, {q["num"]: q for q in kept})
            items += [_compact(q) for q in kept]
            if len(page) < PAGE:
                break
            offset += PAGE
        out[kind] = items if period is None else sorted({q["num"]: q for q in [*old[kind], *items]}.values(), key=lambda q: q["num"])
    store.write_document("questions", out)
    print(f"questions: {len(out['interpellations'])} interpellations, {len(out['writtenQuestions'])} written questions")


def load():
    return store.document("questions", {k: [] for k in KINDS})


def answered(q):
    """A real answer, not only a notice that the deadline was extended."""
    return any(not r["prolongation"] for r in q["replies"])


def days_to_answer(q):
    """Days from sending the question to the first real answer, or None."""
    first = min((r["date"] for r in q["replies"] if not r["prolongation"] and r["date"]), default=None)
    start = q["sent"] or q["received"]
    if not first or not start:
        return None
    return (date.fromisoformat(first) - date.fromisoformat(start)).days


DEADLINE = 21   # days a minister has to answer (Regulamin Sejmu, art. 192 and 195)
# What became of a question, one state each, in this order on the bars (templates/_questions.html fate_bar):
#   ontime     answered, and the Sejm's record gives no day of delay for any recipient
#   late       answered, and a recipient's answer came after the deadline (answerDelayedDays > 0)
#   prolonged  no answer yet, but a notice that the deadline was extended (the new deadline is not in the data)
#   waiting    no answer and no extension, the 21 days not over yet
#   overdue    no answer and no extension, the 21 days over
STATES = ("ontime", "late", "prolonged", "waiting", "overdue")


def state(q, today, recipient=None):
    """The question's state (STATES); for one `recipient`, its delay alone decides "late"."""
    if answered(q):
        delays = [q["late"].get(recipient, 0)] if recipient else list(q["late"].values())
        return "late" if any((d or 0) > 0 for d in delays) else "ontime"
    if any(r["prolongation"] for r in q["replies"]):
        return "prolonged"
    when = q["sent"] or q["received"]
    if when and (today - date.fromisoformat(when)).days > DEADLINE:
        return "overdue"
    return "waiting"


def first_answer(q):
    """The day of the first real answer, or None."""
    return min((r["date"] for r in q["replies"] if not r["prolongation"] and r["date"]), default=None)


def short_recipient(name):
    """A recipient without the word "minister" each time: "minister zdrowia" -> "Zdrowia" (under a column headed
    "Minister"), "minister ds. równości" -> "Równości", "minister - członek Rady Ministrów, koordynator służb
    specjalnych" -> "Koordynator służb specjalnych"; others as they are ("Prezes Rady Ministrów")."""
    s = re.sub(r"\s+", " ", name or "").strip()
    member = "minister - członek Rady Ministrów"
    if s.startswith(member):
        s = s[len(member):].lstrip(" ,") or "członek Rady Ministrów"
    elif s.startswith("minister ds. "):
        s = s[len("minister ds. "):]
    elif s.startswith("minister "):
        s = s[len("minister "):]
    return s[:1].upper() + s[1:]


def slug(name):
    """An address-safe name of a recipient, for its feed: "minister zdrowia" -> "zdrowia"."""
    s = unicodedata.normalize("NFKD", short_recipient(name).lower().replace("ł", "l"))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")
