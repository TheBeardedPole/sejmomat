"""Download votings and prints into data/ (committed) and cache/ (not)."""
import hashlib
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor

from . import api
from .acts import CITE_RE, act_id, clean_bill_lines
from .config import ACTS, CACHE, DATA, REFRESH_LAST_SITTINGS, TERM
from .refs import is_amendment_topic, prints_in_title
from .textract import docx_paragraphs, docx_text, ocr_available, ocr_pdf_text, pdf_text
from .votes import API_CODE

WORKERS = 6


def _write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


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


def fetch_sittings():
    days = api.get("votings")
    sittings = sorted({d["proceeding"] for d in days})
    newest = max(sittings)
    for s in sittings:
        path = DATA / "votings" / f"{s}.json"
        if path.exists() and s <= newest - REFRESH_LAST_SITTINGS:
            continue
        summaries = api.get(f"votings/{s}") or []
        with ThreadPoolExecutor(WORKERS) as pool:
            details = list(pool.map(lambda v: api.get(f"votings/{s}/{v['votingNumber']}"), summaries))
        votings = [_compact_voting(d) for d in details if d]
        votings.sort(key=lambda v: v["votingNumber"])
        _write_json(path, {"sitting": s, "votings": votings})
        print(f"sitting {s}: {len(votings)} votings")


def fetch_people():
    mps = api.get("MP")
    _write_json(DATA / "mps.json", [
        {k: m.get(k) for k in ("id", "firstLastName", "lastName", "club", "active", "districtName", "districtNum",
                               "voivodeship", "birthDate", "educationLevel", "profession", "numberOfVotes",
                               # a mandate that ended (inactiveCause "Zgon" / "Zrzeczenie" / none, waiverDesc in the
                               # Sejm's words) and when MPs took the oath: sejmomat/mandates.py pairs successors
                               "oathDate", "mandateExpiryDate", "inactiveCause", "waiverDesc")}
        for m in mps
    ])
    clubs = api.get("clubs")
    _write_json(DATA / "clubs.json", [{k: c.get(k) for k in ("id", "name")} for c in clubs])
    # Committee membership (committee and MP pages, the games; "function" is set for chairs and deputies).
    committees = api.get("committees") or []
    _write_json(DATA / "committees.json", [
        {"code": c.get("code"), "name": c.get("name"), "type": c.get("type"),
         "members": [{"id": m["id"], "function": m.get("function")} for m in c.get("members") or []]}
        for c in committees
    ])


FIRST_TERM_IN_API = 3   # the API has no MPs for the I and II terms (1991-1997)


def fetch_past_terms():
    """MPs of the earlier terms (name and birth date), to count each current
    MP's terms: data/past_terms.json {term: [[name, birth date], ...]}. Past
    terms do not change, so each is fetched once."""
    path = DATA / "past_terms.json"
    known = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for term in range(FIRST_TERM_IN_API, TERM):
        if str(term) not in known:
            mps = api.get("MP", base=f"https://api.sejm.gov.pl/sejm/term{term}") or []
            known[str(term)] = [[m.get("firstLastName") or "", (m.get("birthDate") or "")[:10]] for m in mps]
    _write_json(path, known)


def fetch_rcl():
    """Government bills' numbers at the Government Legislation Centre (RCL),
    where their work before the Sejm is published: {process number: {"num",
    "link"}}. Only a process's own record has them, so each government bill
    is asked for once; a bill without one is kept as null and not asked again.
    RCL's own site is not fetched: it asks robots not to (robots.txt)."""
    path = DATA / "rcl.json"
    known = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    todo = [p["number"] for p in api.get("processes?limit=5000") or []
            if (p.get("title") or "").startswith("Rządowy") and p["number"] not in known]

    def one(num):
        d = api.get(f"processes/{num}") or {}
        return num, {"num": d["rclNum"], "link": d.get("rclLink")} if d.get("rclNum") else None

    with ThreadPoolExecutor(WORKERS) as pool:
        known.update(pool.map(one, todo))
    _write_json(path, known)
    print(f"rcl: {sum(1 for v in known.values() if v)} government bills with an RCL number, {len(todo)} asked")


def fetch_consultations():
    """The Sejm's own public consultations ("konsultacje społeczne", an online survey run for bills
    from MPs, committees, citizens, and some from the Senate and the President; government bills are
    consulted before they reach the Sejm): {print number: {"number", "start", "end", "results"}}, from
    the API's bill list, one request. The results are a file on sejm.gov.pl, which turns automated
    requests away, so it is only linked (build.consultation_url)."""
    keep = {}
    for b in api.get("bills?limit=5000") or []:
        if b.get("publicConsultation") and b.get("print"):
            keep[b["print"]] = {"number": b["number"], "start": b.get("publicConsultationStartDate"),
                                "end": b.get("publicConsultationEndDate"), "results": bool(b.get("consultationResults"))}
    _write_json(DATA / "consultations.json", keep)
    print(f"consultations: {len(keep)} bills consulted in the Sejm, {sum(v['results'] for v in keep.values())} with results")


def _referenced_prints():
    """(print numbers to fetch, of which probed candidates).

    For amendment votings the additional report ("NNNN-A") is sometimes not
    cited in the title, so it is probed for every cited print.
    """
    every, probed = set(), set()
    for f in (DATA / "votings").glob("*.json"):
        for v in json.loads(f.read_text(encoding="utf-8"))["votings"]:
            nums = prints_in_title(v.get("title"))
            every.update(nums)
            if is_amendment_topic(v.get("topic")):
                probed.update(f"{n}-A" for n in nums if "-" not in n)
    probed -= every
    return every | probed, probed


def _download(num, name):
    path = CACHE / "prints" / num / name
    if not path.exists():
        content = api.get(f"prints/{num}/{name}", binary=True)
        if content is None:
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return path


MISSING_PATH = DATA / "prints" / "_missing.json"


def _fetch_print(num, missing):
    meta_path = DATA / "prints" / f"{num}.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    elif num in missing:
        return
    else:
        raw = api.get(f"prints/{num}")
        if raw is None:
            missing.add(num)
            return
        meta = {k: raw.get(k) for k in ("number", "title", "documentDate", "processPrint", "attachments")}
        _write_json(meta_path, meta)
    attachments = meta.get("attachments") or []
    text_path = DATA / "prints" / f"{num}.txt"
    # Near-empty text means a scanned PDF; retry while it can be improved.
    scanned = text_path.exists() and text_path.stat().st_size < MIN_TEXT_BYTES
    has_docx = any(a.lower().startswith(num.lower()) and a.lower().endswith(".docx") for a in attachments)
    if not text_path.exists() or (scanned and (has_docx or ocr_available())):
        text = _print_text(num, attachments)
        if text is not None:
            tmp = text_path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(text_path)
    # Senate resolutions: the amendment text lives in the .docx; the PDF is
    # often only the Marshal's cover letter.
    docx_path = DATA / "prints" / f"{num}.docx.json"
    if (meta.get("title") or "").startswith("Uchwała Senatu") and not docx_path.exists():
        docs = [a for a in attachments if a.lower().endswith(".docx")]
        if docs and (p := _download(num, docs[0])):
            _write_json(docx_path, docx_paragraphs(p))


MIN_TEXT_BYTES = 300


def _print_text(num, attachments):
    """Text of a print: the PDF's text layer, else its .docx, else OCR."""
    pdfs = [a for a in attachments if a.lower().endswith(".pdf")]
    docs = [a for a in attachments if a.lower().endswith(".docx")]
    main = f"{num}.pdf" if f"{num}.pdf" in pdfs else (pdfs[0] if pdfs else None)
    pdf = _download(num, main) if main else None
    text = pdf_text(pdf) if pdf else ""
    if len(text.strip()) >= MIN_TEXT_BYTES:
        return text
    # Scanned PDF: prefer a .docx with the same content (but not a Senate
    # resolution's docx attached to a cover letter, handled separately).
    same = [d for d in docs if d.lower().startswith(num.lower())]
    if same and (p := _download(num, same[0])):
        return docx_text(docx_paragraphs(p))
    if pdf and ocr_available():
        return ocr_pdf_text(pdf)
    return text if pdf else None


# Reports and Senate resolutions that hold amendments still waiting for a
# vote: fetched before any vote cites them (build.pending_amendments).
PENDING_PRINT_RE = re.compile(r"^(Dodatkowe sprawozdanie Komisji|Sprawozdanie Komisji|Uchwała Senatu w sprawie ustawy)")


def _pending_prints():
    """Reports and Senate resolutions (amendments not yet voted on), the
    first print of every open process (the signatures under MPs' bills, for
    frozen bills: sejmomat/pending.py), and the Presidium's motions on
    committee membership, some of which are adopted without a vote
    (sejmomat/memberships.py)."""
    from .memberships import is_motion
    from .processes import load
    reports = {p["number"] for p in api.get("prints") or []
               if PENDING_PRINT_RE.match(p.get("title") or "") or is_motion(p.get("title") or "")}
    return reports | {n for n, p in load().items() if not p["closed"]}


def fetch_prints():
    every, probed = _referenced_prints()
    try:
        pending = _pending_prints() - every
    except Exception as e:  # the list of all prints is for amendments not yet voted on; votes come first
        print(f"prints: list of all prints not read ({e})")
        pending = set()
    every |= pending
    todo = sorted(every, key=lambda n: (int(re.match(r"\d+", n)[0]), n))
    # Print numbers known not to exist (mostly probed "NNNN-A" candidates).
    missing = set(json.loads(MISSING_PATH.read_text())) if MISSING_PATH.exists() else set()
    def one(n):
        try:
            _fetch_print(n, missing)
        except Exception as e:  # the API times out now and then: the print is tried again next time
            print(f"print {n}: not fetched ({e})")

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(one, todo))
        # Root prints of each legislative process name the bill; votings at
        # the Senate stage often do not cite them.
        roots = set()
        for n in todo:
            path = DATA / "prints" / f"{n}.json"
            if path.exists():
                roots.update(json.loads(path.read_text(encoding="utf-8")).get("processPrint") or [])
        list(pool.map(one, sorted(roots - every)))
    _write_json(MISSING_PATH, sorted(missing))
    print(f"prints: {len(todo)} referenced (incl. {len(probed)} probed, {len(pending)} reports not yet voted on), "
          f"{len(roots - every)} process roots")


def _fetch_act(eli_id):
    base = ACTS / eli_id.replace("/", "-")
    if base.with_suffix(".txt").exists():
        return
    meta = api.get(f"acts/{eli_id}", base=api.ELI)
    if meta is None:
        return
    keep = {k: meta.get(k) for k in ("ELI", "title", "type", "status", "announcementDate", "references")}
    pdf = api.get(f"acts/{eli_id}/text.pdf", base=api.ELI, binary=True) if meta.get("textPDF") else None
    if pdf is None:
        return
    base.parent.mkdir(parents=True, exist_ok=True)
    tmp = base.with_suffix(".pdf")
    tmp.write_bytes(pdf)
    text = pdf_text(tmp)
    tmp.unlink()
    _write_json(base.with_suffix(".json"), keep)
    base.with_suffix(".txt").write_text(text, encoding="utf-8")


PASSED = DATA / "passed"   # the act as the Sejm passed it (third reading), which the Senate amends


def _stages(stages):
    for st in stages or []:
        yield st
        yield from _stages(st.get("children"))


def _fetch_passed(root):
    """The act as passed at the third reading, for the bill whose process starts with print
    `root`: the process's "textAfter3" PDF as text, data/passed/<root>.txt (and .json, its URL)."""
    base = PASSED / root
    if base.with_suffix(".txt").exists():
        return
    proc = api.get(f"processes/{root}")
    url = next((st.get("textAfter3") for st in _stages((proc or {}).get("stages")) if st.get("textAfter3")), None)
    if not url:
        return
    pdf = api.get(url.rsplit("/sejm/term", 1)[1].split("/", 1)[1], binary=True) if "/sejm/term" in url else None
    if not pdf:
        return
    base.parent.mkdir(parents=True, exist_ok=True)
    tmp = base.with_suffix(".pdf")
    tmp.write_bytes(pdf)
    text = pdf_text(tmp)
    tmp.unlink()
    _write_json(base.with_suffix(".json"), {"process": root, "url": url})
    base.with_suffix(".txt").write_text(text, encoding="utf-8")


def fetch_passed():
    """The acts as passed by the Sejm for every bill the Senate amended (its resolution's print),
    so Senate amendments are compared with what they amend. Kept in data/passed and committed."""
    roots = set()
    for meta_path in (DATA / "prints").glob("*.json"):
        if "." in meta_path.stem or meta_path.stem.startswith("_"):
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if isinstance(meta, dict) and (meta.get("title") or "").startswith("Uchwała Senatu"):
            roots.update(meta.get("processPrint") or [])
    missing = sorted(r for r in roots if not (PASSED / f"{r}.txt").exists())
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(_fetch_passed, missing))
    have = sum(1 for r in roots if (PASSED / f"{r}.txt").exists())
    print(f"passed acts: {have}/{len(roots)} bills the Senate amended")


def fetch_acts():
    """Consolidated texts of acts that bills, committee reports and amendments change (a bill
    before its first reading too: its print page shows what it would change).

    Kept in data/acts and committed, like the print texts, so every build
    has them without re-downloading from the slow ELI API.
    """
    wanted = set()
    for meta_path in (DATA / "prints").glob("*.json"):
        if "." in meta_path.stem or meta_path.stem.startswith("_"):
            continue
        title = json.loads(meta_path.read_text(encoding="utf-8")).get("title") or ""
        text_path = meta_path.with_suffix(".txt")
        if not ("prawozdanie" in title or "projekt ustawy" in title.lower()) or not text_path.exists():
            continue
        flat = "\n".join(clean_bill_lines(text_path.read_text(encoding="utf-8")))
        wanted.update(act_id(m.groupdict()) for m in CITE_RE.finditer(flat))
    missing = sorted(e for e in wanted if not (ACTS / f"{e.replace('/', '-')}.txt").exists())
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(_fetch_act, missing))
    have = sum(1 for e in wanted if (ACTS / f"{e.replace('/', '-')}.txt").exists())
    print(f"acts: {have}/{len(wanted)} cited acts available")


def ocr_scanned():
    """OCR every print whose PDF had no text layer (and no usable .docx)."""
    if not ocr_available():
        raise SystemExit("Tesseract not found: install tesseract with Polish data "
                         "(dnf install tesseract tesseract-langpack-pol)")
    todo = sorted(
        p.stem for p in (DATA / "prints").glob("*.txt")
        if p.stat().st_size < MIN_TEXT_BYTES and "." not in p.stem
    )
    print(f"OCR: {len(todo)} scanned prints")
    done = 0

    def one(num):
        nonlocal done
        meta = json.loads((DATA / "prints" / f"{num}.json").read_text(encoding="utf-8"))
        text = _print_text(num, meta.get("attachments") or [])
        if text and len(text.strip()) >= MIN_TEXT_BYTES:
            path = DATA / "prints" / f"{num}.txt"
            tmp = path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(path)
        done += 1
        print(f"  [{done}/{len(todo)}] {num}: {len((text or '').strip())} chars", flush=True)

    # Tesseract is CPU-bound; one worker per core is plenty.
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
        list(pool.map(one, todo))


def _data_state():
    """Fingerprint of the votings and the set of print texts on disk."""
    digest = hashlib.sha256()
    for path in sorted((DATA / "votings").glob("*.json")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    for path in sorted((DATA / "prints").glob("*.txt")):
        digest.update(path.name.encode())
    return digest.hexdigest()


ACTS_SCANNED = ACTS / "_scanned.txt"  # data fingerprint at the last completed acts scan


def run():
    """Fetch votings and prints; look for newly amended acts only when there
    is something new since the last completed acts scan (a new sitting, new
    votes or new prints). Between sittings nothing changes, so the scan and
    the slow ELI API are skipped. `python -m sejmomat acts` forces the step."""
    from . import agenda, committees, processes, questions, speeches, store, vetoes  # they build on this module
    if store.DATABASE:   # it would read what is stored from the database and write the files
        raise SystemExit("fetch still writes the files in data/: run it without SEJMOMAT_DB")
    try:
        agenda.fetch()
    except Exception as e:  # the calendar is a nice-to-have; votes come first
        print(f"proceedings: not updated ({e})")
    fetch_people()
    try:
        fetch_past_terms()
    except Exception as e:  # counts terms; not worth failing the update for
        print(f"past terms: not updated ({e})")
    try:
        fetch_rcl()
    except Exception as e:  # a link per bill; not worth failing the update for
        print(f"rcl: not updated ({e})")
    try:
        fetch_consultations()
    except Exception as e:  # dates and a link per bill; as the RCL link
        print(f"consultations: not updated ({e})")
    try:
        committees.fetch()
    except Exception as e:  # as the calendar
        print(f"committees: not updated ({e})")
    try:
        questions.fetch()
    except Exception as e:  # as the calendar
        print(f"questions: not updated ({e})")
    fetch_sittings()
    try:
        processes.fetch()
    except Exception as e:  # stages of bills, for frozen bills and amendments not yet voted on
        print(f"processes: not updated ({e})")
    try:
        vetoes.fetch()
    except Exception as e:  # the President's vetoes: new motions read (OCR) once
        print(f"vetoes: not updated ({e})")
    fetch_prints()
    try:
        fetch_passed()
    except Exception as e:  # for comparing Senate amendments; not worth failing the update for
        print(f"passed acts: not updated ({e})")
    speeches.fetch()
    state = _data_state()
    if ACTS_SCANNED.exists() and ACTS_SCANNED.read_text().strip() == state:
        print("acts: no new votings or prints since the last scan, skipping")
        return
    fetch_acts()
    # recorded only after a scan that ran to the end, so a failed one is retried
    ACTS_SCANNED.write_text(state + "\n")
