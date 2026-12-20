"""Legislative processes: every bill and draft resolution of the term with
the dated stages it has been through, from the API's processes records.

data/processes.json: {number: {"number", "title", "type", "submitted"
(processStartDate), "changed" (changeDate), "closed" (closureDate or None),
"passed", "urgency", "description" (what the bill is about, from the
Sejm), "prints" (considered jointly), "stages": [{"date",
"name", "decision", "committee", "depth"}]}}. The Sejm adds stages without
touching changeDate (a first reading in a committee, the President's
signature), so a process is fetched every time while it is open and for
SETTLED days after it closes, and later only when the list gives it another
changeDate (about 600 requests, a minute).

`frozen()` finds bills held up: not sent to a first reading by the Marshal,
or not taken up or not reported on by the committees they were sent to.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from . import api
from . import store

PAGE = 1000
WORKERS = 4
SETTLED = 120   # days; the latest stage of the term's closed processes came 76 days after closing (December 2026)
# types of process looked at for frozen bills: bills and draft resolutions
KINDS = {"BILL": "projekt ustawy", "DRAFT_RESOLUTION": "projekt uchwały"}


def _stages(stages, depth=0):
    out = []
    for s in stages or []:
        out.append({"date": s.get("date"), "name": s.get("stageName") or "", "decision": s.get("decision") or "",
                    "committee": s.get("committeeCode") or "", "depth": depth})
        out += _stages(s.get("children"), depth + 1)
    return out


def may_change(summary):
    """Whether the Sejm may still add to a process without changing its changeDate."""
    closed = summary.get("closureDate")
    return not closed or closed[:10] >= (date.today() - timedelta(days=SETTLED)).isoformat()


def _one(summary):
    """The process as kept, or None when its record does not come: what is stored stays until the next time."""
    try:
        full = api.get(f"processes/{summary['number']}")
    except Exception as e:
        print(f"process {summary['number']}: not fetched ({e})")
        return None
    if not full:
        return None
    store.write_raw("process", {summary["number"]: full})
    return {
        "number": summary["number"], "title": summary.get("title") or "",
        "type": summary.get("documentTypeEnum"), "submitted": summary.get("processStartDate"),
        "changed": summary.get("changeDate"), "closed": summary.get("closureDate"),
        "passed": bool(summary.get("passed")), "urgency": full.get("urgencyStatus"),
        "description": full.get("description") or "",
        "prints": summary.get("printsConsideredJointly") or [],
        "stages": _stages(full.get("stages")),
    }


def fetch(period=None, also=()):
    """Processes new, changed or not settled yet; of a `period`, those begun in it and the numbers in `also`."""
    stored = load()
    lacks = store.lacks_raw("process")
    listed, offset = [], 0
    while True:
        page = api.get(f"processes?limit={PAGE}&offset={offset}") or []
        listed += page
        if len(page) < PAGE:
            break
        offset += PAGE
    # also those stored before descriptions were kept (used for frozen bills and for tagging)
    todo = [p for p in listed if p.get("documentTypeEnum") in KINDS
            and (p["number"] not in stored or stored[p["number"]]["changed"] != p.get("changeDate") or may_change(p)
                 or "description" not in stored[p["number"]] or (period and lacks(p["number"])))
            and (period is None or p["number"] in also or period.holds(p.get("processStartDate")))]

    def save():
        store.write_document("processes", dict(sorted(stored.items(), key=lambda kv: (int(kv[0].split("-")[0]) if kv[0][:1].isdigit() else 0, kv[0]))))

    changed = failed = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        for i, p in enumerate(pool.map(_one, todo), 1):
            if p is None:
                failed += 1
                continue
            changed += stored.get(p["number"]) != p
            stored[p["number"]] = p
            if i % 100 == 0:   # the first run is long: keep what is done
                save()
                print(f"processes: {i} of {len(todo)}", flush=True)
    save()
    print(f"processes: {len(listed)} listed, {len(todo)} fetched, {changed} new or changed"
          + (f", {failed} not fetched" if failed else ""))


def load():
    return store.document("processes", {})
