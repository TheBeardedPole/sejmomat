"""Download the Sejm's data into the store (sejmomat/store.py: the files in data/, or the database)
and the documents it is read from into cache/ (not committed)."""
import argparse
import os
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

from . import api, period as periods, store
from .acts import CITE_RE, act_id, clean_bill_lines
from .config import CACHE, REFRESH_LAST_SITTINGS, TERM
from .refs import is_amendment_topic, prints_in_title
from .textract import docx_paragraphs, docx_text, ocr_available, ocr_pdf_text, pdf_text
from .votes import API_CODE

WORKERS = 6


def _compact_voting(d):
    """Keep the summary fields and group individual ballots by club and vote.

    ballots = {club: {"Y": [mp ids], "N": [...], "A": [...], "X": [...]}}
    Club is the MP's club at the time of the vote.
    """
    ballots = {}
    for b in d.get("votes") or []:
        code = API_CODE.get(b.get("vote"))
        if code is None:  # ON_LIST votings (elections) have no yes/no ballots
            continue
        ballots.setdefault(b.get("club") or "?", {}).setdefault(code, []).append(b["MP"])
    keep = ("votingNumber", "date", "sittingDay", "kind", "title", "topic",
            "description", "majorityType", "majorityVotes", "yes", "no",
            "abstain", "notParticipating", "totalVoted")
    out = {k: d.get(k) for k in keep if d.get(k) is not None}
    out["ballots"] = ballots
    return out


def fetch_sittings(period=None):
    """Sittings not stored yet, and the latest again; of a `period` only its own, also those whose original records
    are missing."""
    days = api.get("votings")
    sittings = sorted({d["proceeding"] for d in days})
    newest = max(sittings)
    stored, lacks = set(store.sitting_numbers()), store.lacks_raw("vote")
    for s in sittings:
        if period and s not in period.sittings:
            continue
        if s in stored and s <= newest - REFRESH_LAST_SITTINGS and not (period and lacks(f"{s}/")):
            continue
        summaries = api.get(f"votings/{s}") or []
        with ThreadPoolExecutor(WORKERS) as pool:
            details = list(pool.map(lambda v: api.get(f"votings/{s}/{v['votingNumber']}"), summaries))
        votings = [_compact_voting(d) for d in details if d]
        votings.sort(key=lambda v: v["votingNumber"])
        store.write_raw("vote", {f"{s}/{d['votingNumber']}": d for d in details if d})
        store.write_sitting({"sitting": s, "votings": votings})
        print(f"sitting {s}: {len(votings)} votings")


def fetch_people():
    mps = api.get("MP")
    store.write_raw("mp", {m["id"]: m for m in mps})
    store.write_document("mps", [
        {k: m.get(k) for k in ("id", "firstLastName", "lastName", "club", "active", "districtName", "districtNum",
                               "voivodeship", "birthDate", "educationLevel", "profession", "numberOfVotes",
                               # a mandate that ended (inactiveCause "Zgon" / "Zrzeczenie" / none, waiverDesc in the
                               # Sejm's words) and when MPs took the oath: sejmomat/mandates.py pairs successors
                               "oathDate", "mandateExpiryDate", "inactiveCause", "waiverDesc")}
        for m in mps
    ])
    clubs = api.get("clubs")
    store.write_raw("club", {c["id"]: c for c in clubs})
    store.write_document("clubs", [{k: c.get(k) for k in ("id", "name")} for c in clubs])
    # Committee membership (committee and MP pages, the games; "function" is set for chairs and deputies).
    committees = api.get("committees") or []
    store.write_raw("committee", {c["code"]: c for c in committees})
    store.write_document("committees", [
        {"code": c.get("code"), "name": c.get("name"), "type": c.get("type"),
         "members": [{"id": m["id"], "function": m.get("function")} for m in c.get("members") or []]}
        for c in committees
    ])


FIRST_TERM_IN_API = 3   # the API has no MPs for the I and II terms (1991-1997)


def fetch_past_terms():
    """MPs of the earlier terms (name and birth date), to count each current
    MP's terms: data/past_terms.json {term: [[name, birth date], ...]}. Past
    terms do not change, so each is fetched once."""
    known = store.document("past_terms", {})
    for term in range(FIRST_TERM_IN_API, TERM):
        if str(term) not in known:
            mps = api.get("MP", base=f"https://api.sejm.gov.pl/sejm/term{term}") or []
            known[str(term)] = [[m.get("firstLastName") or "", (m.get("birthDate") or "")[:10]] for m in mps]
    store.write_document("past_terms", known)


def fetch_rcl(period=None):
    """Government bills' numbers at the Government Legislation Centre (RCL),
    where their work before the Sejm is published: {process number: {"num",
    "link"}}. Only a process's own record has them, so each government bill
    is asked for until it has one; without one it is kept as null, and asked again
    while its record may still change (processes.may_change).
    RCL's own site is not fetched: it asks robots not to (robots.txt).
    Of a `period`, the bills brought in it."""
    from .processes import may_change
    known = store.document("rcl", {})
    todo = [p["number"] for p in api.get("processes?limit=5000") or []
            if (p.get("title") or "").startswith("Rządowy")
            and (p["number"] not in known or (known[p["number"]] is None and may_change(p)))
            and (period is None or period.holds(p.get("processStartDate")))]

    def one(num):
        d = api.get(f"processes/{num}") or {}
        if d:
            store.write_raw("process", {num: d})
        return num, {"num": d["rclNum"], "link": d.get("rclLink")} if d.get("rclNum") else None

    with ThreadPoolExecutor(WORKERS) as pool:
        known.update(pool.map(one, todo))
    store.write_document("rcl", known)
    print(f"rcl: {sum(1 for v in known.values() if v)} government bills with an RCL number, {len(todo)} asked")


def fetch_consultations():
    """The Sejm's own public consultations ("konsultacje społeczne", an online survey run for bills
    from MPs, committees, citizens, and some from the Senate and the President; government bills are
    consulted before they reach the Sejm): {print number: {"number", "start", "end", "results"}}, from
    the API's bill list, one request. The results are a file on sejm.gov.pl, which turns automated
    requests away, so it is only linked (build.consultation_url)."""
    keep, bills = {}, api.get("bills?limit=5000") or []
    store.write_raw("bill", {b["number"]: b for b in bills if b.get("number")})
    for b in bills:
        if b.get("publicConsultation") and b.get("print"):
            keep[b["print"]] = {"number": b["number"], "start": b.get("publicConsultationStartDate"),
                                "end": b.get("publicConsultationEndDate"), "results": bool(b.get("consultationResults"))}
    store.write_document("consultations", keep)
    print(f"consultations: {len(keep)} bills consulted in the Sejm, {sum(v['results'] for v in keep.values())} with results")


def _referenced_prints(period=None):
    """(print numbers to fetch, of which probed candidates); of a `period`, those its sittings voted on.

    For amendment votings the additional report ("NNNN-A") is sometimes not
    cited in the title, so it is probed for every cited print.
    """
    every, probed = set(), set()
    for sitting in store.sittings():
        if period and sitting["sitting"] not in period.sittings:
            continue
        for v in sitting["votings"]:
            nums = prints_in_title(v.get("title"))
            every.update(nums)
            if is_amendment_topic(v.get("topic")):
                probed.update(f"{n}-A" for n in nums if "-" not in n)
    probed -= every
    return every | probed, probed


def _download(num, name, again=False):
    path = CACHE / "prints" / num / name
    if again or not path.exists():
        content = api.get(f"prints/{num}/{name}", binary=True)
        if content is None:
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return path


PRINT_FIELDS = ("number", "title", "documentDate", "processPrint", "attachments")
# Prints stored before December 2026 have no changeDate. The oldest of them were fetched by this day, so a later
# change may be missing from ours: their files are read again once, and the date is kept from then on.
FIRST_PRINTS = "2026-10-10"


def _outdated(meta, record):
    """Whether the Sejm's record of a stored print says it has changed: in what we keep, or in its files (replaced
    under the same name, with a later changeDate)."""
    return (any(record.get(k) != meta.get(k) for k in PRINT_FIELDS)
            or (record.get("changeDate") or "") > (meta.get("changeDate") or FIRST_PRINTS))


def _refresh_print(num, meta, record):
    """A stored print the Sejm has changed: its files read again, and only then its record replaced, so that one whose
    files do not come is tried again next time."""
    attachments = record.get("attachments") or []
    text, ocr = _read_print(num, attachments, again=True)
    if text is None and any(a.lower().endswith((".pdf", ".docx")) for a in attachments):
        raise ValueError("its files did not come")
    stored = store.print_text(num)
    # The same scan: the text we have is the better one where there is no OCR now, and where OCR reads it nearly the
    # same, as each reading has its own misprints ("pkt 1", "pkt I") and some were put right by a better one.
    same_file = _main_pdf(num, attachments) == _main_pdf(num, meta.get("attachments") or [])
    keep = text is not None and stored and same_file and (
        len(text.strip()) < MIN_TEXT_BYTES <= len(stored.strip()) or (ocr and _alike(stored, text) >= SAME_SCAN))
    paragraphs = _senate_docx(num, record, again=True)
    store.write_print(num, record)
    if text is not None and text != stored and not keep:
        store.write_print_text(num, text)
        store.write_acts_scanned("")   # it may cite other acts: they are looked for again
    if paragraphs is not None and paragraphs != store.print_docx(num):
        store.write_print_docx(num, paragraphs)


SAME_SCAN = 0.95   # of the words; the same scans read twice were 98-99% alike (December 2026)


def _alike(a, b):
    """The share of words two texts have in common, 0 to 1 (their order aside, so it is quick on long texts)."""
    return SequenceMatcher(None, a.split(), b.split(), autojunk=False).quick_ratio()


def _fetch_print(num, missing, again=lambda num: False):
    """`again`: whether a stored print's record is to be asked for."""
    meta = store.print_meta(num)
    if meta is None and num in missing:
        return
    raw = api.get(f"prints/{num}") if meta is None or again(num) else None
    if meta is None and raw is None:
        missing.add(num)
        return
    if raw is not None:
        store.write_raw("print", {num: raw})
        new = {k: raw.get(k) for k in (*PRINT_FIELDS, "changeDate") if k in PRINT_FIELDS or raw.get(k)}
        if meta is None:
            store.write_print(num, new)
            meta = new
        elif _outdated(meta, new):
            _refresh_print(num, meta, new)
            return
    attachments = meta.get("attachments") or []
    stored = store.print_text(num)
    # Near-empty text means a scanned PDF; retry while it can be improved.
    scanned = stored is not None and store.print_size(num) < MIN_TEXT_BYTES
    has_docx = any(a.lower().startswith(num.lower()) and a.lower().endswith(".docx") for a in attachments)
    if stored is None or (scanned and (has_docx or ocr_available())):
        text = _print_text(num, attachments)
        if text is not None and text != stored:
            store.write_print_text(num, text)
    if store.print_docx(num) is None and (paragraphs := _senate_docx(num, meta)) is not None:
        store.write_print_docx(num, paragraphs)


def _senate_docx(num, meta, again=False):
    """Senate resolutions: the amendment text lives in the .docx; the PDF is often only the Marshal's cover letter."""
    docs = [a for a in meta.get("attachments") or [] if a.lower().endswith(".docx")]
    if docs and (meta.get("title") or "").startswith("Uchwała Senatu") and (p := _download(num, docs[0], again)):
        return docx_paragraphs(p)
    return None


MIN_TEXT_BYTES = 300


def _main_pdf(num, attachments):
    pdfs = [a for a in attachments if a.lower().endswith(".pdf")]
    return f"{num}.pdf" if f"{num}.pdf" in pdfs else (pdfs[0] if pdfs else None)


def _print_text(num, attachments):
    return _read_print(num, attachments)[0]


def _read_print(num, attachments, again=False):
    """(text of a print, whether OCR read it): the PDF's text layer, else its .docx, else OCR. `again`: its files are
    downloaded anew."""
    docs = [a for a in attachments if a.lower().endswith(".docx")]
    main = _main_pdf(num, attachments)
    pdf = _download(num, main, again) if main else None
    text = pdf_text(pdf) if pdf else ""
    if len(text.strip()) >= MIN_TEXT_BYTES:
        return text, False
    # Scanned PDF: prefer a .docx with the same content (but not a Senate
    # resolution's docx attached to a cover letter, handled separately).
    same = [d for d in docs if d.lower().startswith(num.lower())]
    if same and (p := _download(num, same[0], again)):
        return docx_text(docx_paragraphs(p)), False
    if pdf and ocr_available():
        return ocr_pdf_text(pdf), True
    return (text if pdf else None), False


# Reports and Senate resolutions that hold amendments still waiting for a
# vote: fetched before any vote cites them (build.pending_amendments).
PENDING_PRINT_RE = re.compile(r"^(Dodatkowe sprawozdanie Komisji|Sprawozdanie Komisji|Uchwała Senatu w sprawie ustawy)")


def _pending_prints(listed):
    """Reports and Senate resolutions (amendments not yet voted on), the
    first print of every open process (the signatures under MPs' bills, for
    frozen bills: sejmomat/pending.py), the Presidium's motions on
    committee membership, some of which are adopted without a vote
    (sejmomat/memberships.py), and every print on the next sitting's agenda
    (the government's motions too, before their vote)."""
    from . import agenda
    from .memberships import is_motion
    from .processes import load
    reports = {p["number"] for p in listed
               if PENDING_PRINT_RE.match(p.get("title") or "") or is_motion(p.get("title") or "")}
    upcoming, _ = agenda.upcoming()
    on_agenda = {n for g in (upcoming or {}).get("groups", []) for item in g["items"] for n in item["prints"]}
    return reports | on_agenda | {n for n, p in load().items() if not p["closed"]}


def fetch_prints(period=None):
    """The prints votes cite, with those still waiting for one and the stored ones the Sejm has changed since; of a
    `period`, the prints voted on in it. Returns the first prints of their processes."""
    every, probed = _referenced_prints(period)
    again, changed, listed = store.lacks_raw("print"), set(), {}
    try:
        if period is None:
            listed = {p["number"]: p for p in api.get("prints") or []}
            store.write_raw("print", listed)
            changed = {n for n in store.print_numbers() if n in listed and _outdated(store.print_meta(n), listed[n])}
            again = changed.__contains__
        pending = _pending_prints(listed.values()) - every if period is None else set()
    except Exception as e:  # the list of all prints is for amendments not yet voted on; votes come first
        print(f"prints: list of all prints not read ({e})")
        pending, again = set(), changed.__contains__
    every |= pending | changed
    todo = sorted(every, key=lambda n: (int(re.match(r"\d+", n)[0]), n))
    # Print numbers known not to exist (mostly probed "NNNN-A" candidates).
    missing = set(store.missing_prints()) - set(listed)
    def one(n):
        try:
            _fetch_print(n, missing, again)
        except Exception as e:  # the API times out now and then: the print is tried again next time
            print(f"print {n}: not fetched ({e})")

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(one, todo))
        # Root prints of each legislative process name the bill; votings at
        # the Senate stage often do not cite them.
        roots = set()
        for n in todo:
            roots.update((store.print_meta(n) or {}).get("processPrint") or [])
        list(pool.map(one, sorted(roots - every)))
    store.write_missing_prints(missing)
    print(f"prints: {len(todo)} referenced (incl. {len(probed)} probed, {len(pending)} reports not yet voted on, "
          f"{len(changed)} changed by the Sejm), "
          f"{len(roots - every)} process roots")
    return roots


def _pdf_text(content):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "act.pdf"
        path.write_bytes(content)
        return pdf_text(path)


def _fetch_act(eli_id):
    meta = api.get(f"acts/{eli_id}", base=api.ELI)
    if meta is None:
        return
    store.write_raw("act", {eli_id: meta})
    keep = {k: meta.get(k) for k in ("ELI", "title", "type", "status", "announcementDate", "references")}
    pdf = api.get(f"acts/{eli_id}/text.pdf", base=api.ELI, binary=True) if meta.get("textPDF") else None
    if pdf is not None:
        store.write_act(eli_id, keep, _pdf_text(pdf))


def _stages(stages):
    for st in stages or []:
        yield st
        yield from _stages(st.get("children"))


def _fetch_passed(root):
    """The act as passed at the third reading, for the bill whose process starts with print
    `root`: the process's "textAfter3" PDF as text, with its URL."""
    proc = api.get(f"processes/{root}")
    url = next((st.get("textAfter3") for st in _stages((proc or {}).get("stages")) if st.get("textAfter3")), None)
    if not url:
        return
    pdf = api.get(url.rsplit("/sejm/term", 1)[1].split("/", 1)[1], binary=True) if "/sejm/term" in url else None
    if pdf:
        store.write_passed({"process": root, "url": url}, _pdf_text(pdf))


def fetch_passed():
    """The acts as passed by the Sejm for every bill the Senate amended (its resolution's print),
    so Senate amendments are compared with what they amend."""
    roots = set()
    for num in store.print_numbers():
        meta = store.print_meta(num)
        if (meta.get("title") or "").startswith("Uchwała Senatu"):
            roots.update(meta.get("processPrint") or [])
    missing = sorted(roots - set(store.passed_roots()))
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(_fetch_passed, missing))
    have = len(roots & set(store.passed_roots()))
    print(f"passed acts: {have}/{len(roots)} bills the Senate amended")


def fetch_acts():
    """Consolidated texts of acts that bills, committee reports and amendments change (a bill
    before its first reading too: its print page shows what it would change).

    Kept, like the print texts, so every build has them without
    re-downloading from the slow ELI API.
    """
    wanted = set()
    for num in store.print_numbers():
        title = store.print_meta(num).get("title") or ""
        if not ("prawozdanie" in title or "projekt ustawy" in title.lower()) or (text := store.print_text(num)) is None:
            continue
        flat = "\n".join(clean_bill_lines(text))
        wanted.update(act_id(m.groupdict()) for m in CITE_RE.finditer(flat))
    missing = sorted(wanted - set(store.act_ids()))
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(_fetch_act, missing))
    have = len(wanted & set(store.act_ids()))
    print(f"acts: {have}/{len(wanted)} cited acts available")


def ocr_scanned():
    """OCR every print whose PDF had no text layer (and no usable .docx)."""
    if not ocr_available():
        raise SystemExit("Tesseract not found: install tesseract with Polish data "
                         "(dnf install tesseract tesseract-langpack-pol)")
    todo = sorted(
        n for n in store.print_text_numbers() if store.print_size(n) < MIN_TEXT_BYTES
    )
    print(f"OCR: {len(todo)} scanned prints")
    done = 0

    def one(num):
        nonlocal done
        meta = store.print_meta(num)
        text = _print_text(num, meta.get("attachments") or [])
        if text and len(text.strip()) >= MIN_TEXT_BYTES:
            store.write_print_text(num, text)
        done += 1
        print(f"  [{done}/{len(todo)}] {num}: {len((text or '').strip())} chars", flush=True)

    # Tesseract is CPU-bound; one worker per core is plenty.
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
        list(pool.map(one, todo))


def _optional(name, step, *args):
    """A step whose failure must not stop the rest: votes come first, and it is tried again next time."""
    try:
        return step(*args)
    except Exception as e:
        print(f"{name}: not updated ({e})")


KINDS = ("votes", "prints", "speeches", "committees", "questions", "acts", "vetoes")


def run(period=None, only=None):
    """Fetch what is new: of the whole term, or of a `period` (sejmomat/period.py), and `only` some of KINDS. The
    calendar, MPs, clubs and committees always come, as the rest refers to them.

    Newly amended acts are looked for only when there is something new since the last completed acts scan (a new
    sitting, new votes or new prints). Between sittings nothing changes, so the scan and the slow ELI API are skipped.
    `python -m sejmomat acts` forces the step, as does asking for acts only."""
    from . import agenda, committees, processes, questions, speeches, vetoes  # they build on this module
    started = store.now()

    def wanted(kind):
        return only is None or kind in only

    _optional("proceedings", agenda.fetch, None, period)
    fetch_people()
    if only is None:
        _optional("past terms", fetch_past_terms)   # counts terms
    if wanted("prints"):
        _optional("rcl", fetch_rcl, period)   # a link per bill
        _optional("consultations", fetch_consultations)   # dates and a link per bill
    if wanted("committees"):
        _optional("committees", committees.fetch, None, period)
    if wanted("questions"):
        _optional("questions", questions.fetch, period)
    if wanted("votes"):
        fetch_sittings(period)
    # Stages of bills, for frozen bills and amendments not yet voted on. The open bills' prints are fetched too, so
    # bills come first; of a period, the bills are those whose prints it voted on, so prints do.
    if wanted("prints") and period is None:
        _optional("processes", processes.fetch)
    if wanted("vetoes"):
        _optional("vetoes", vetoes.fetch, period)   # the President's vetoes: new motions read (OCR) once
    if wanted("prints"):
        roots = fetch_prints(period)
        if period is not None:
            _optional("processes", processes.fetch, period, roots)
        _optional("passed acts", fetch_passed)   # for comparing Senate amendments
    if wanted("speeches"):
        speeches.fetch(period=period)
    if wanted("acts"):
        state = store.fingerprint()
        if store.acts_scanned() == state and only is None:
            print("acts: no new votings or prints since the last scan, skipping")
        else:
            fetch_acts()
            # recorded only after a scan that ran to the end, so a failed one is retried
            store.write_acts_scanned(state)
    if new := store.new_fields(started):
        print("new fields in the Sejm's records: " + ", ".join(f"{kind} {field}" for kind, field in new))


def main(argv):
    """`python -m sejmomat fetch`: what is new, as the site's updates run it, or a period (docs/dane.md, part B 2).

    With SEJMOMAT_DB naming a database that does not exist, a new one is started from the period, or from the last
    sittings; plain fetches go on from there. It is marked partial, so no site is built from it."""
    ap = argparse.ArgumentParser(prog="python -m sejmomat fetch", description="Fetch the Sejm's data: what is new, or a period of the term.")
    ap.add_argument("--sittings", metavar="68-71,73", help="these sittings and the days they cover")
    ap.add_argument("--since", type=periods.day, metavar="YYYY-MM-DD", help="from this day")
    ap.add_argument("--until", type=periods.day, metavar="YYYY-MM-DD", help="to this day")
    ap.add_argument("--only", metavar=",".join(KINDS), help="some kinds only")
    args = ap.parse_args(argv)
    if args.sittings and (args.since or args.until):
        ap.error("--sittings or --since/--until, not both")
    only = None
    if args.only is not None:
        only = {k.strip() for k in args.only.split(",")}
        if only - set(KINDS):
            ap.error(f"--only: no {', '.join(sorted(only - set(KINDS)))!r}; there are {', '.join(KINDS)}")
    period = None
    try:
        new = store.missing_database()
        if new or args.sittings or args.since or args.until:
            calendar = api.get("proceedings") or []
            if args.sittings:
                period = periods.of_sittings(calendar, args.sittings)
            elif args.since or args.until:
                period = periods.of_days(calendar, args.since, args.until)
            else:
                period = periods.latest(calendar, date.today().isoformat(), FIRST_SITTINGS)
    except ValueError as e:
        ap.error(str(e))
    if new:
        store.start_database(period.start)
        print(f"a new database, from {period.start}")
    since = store.partial_since()
    if period is None and since:
        period = periods.of_days(api.get("proceedings") or [], since)
    if period:
        print(f"period: {period}")
    run(period, only)


FIRST_SITTINGS = 2   # what a new database starts with
