"""The data layer (docs/dane.md, part B 3): the one place the site's code reads and writes the Sejm's data.

Everything `python -m sejmomat fetch` downloads goes through these functions: the MPs, clubs and committees, the
votes, prints and their texts, the acts in force, the acts as passed, the transcripts, committee meetings, agendas,
questions, processes, vetoes, earlier terms, RCL numbers and consultations. They use the JSON and text files in
data/, or, when SEJMOMAT_DB names one, the SQLite database (sejmomat/database.py): the same fetch must leave the same
data in either, and a build from either must give the same site. Each write is whole or not at all (a file replaced
in one step, a transaction), and safe from the fetch's worker threads.

What we write or collected by hand (data/ai/, kompas*, tags, parties, interests, seating, schools, survey, election,
geo, districts, social) stays in git and is read where it is used.

The database also keeps the Sejm's own records whole (`write_raw`); the files have no place for them.
"""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from . import database, search as searching
from . import config

DATABASE = os.environ.get("SEJMOMAT_DB", "").strip()   # unset: the files
# The folder of the fetched files: data/, or another holding the same layout (SEJMOMAT_DATA; tests/sample/data, the
# sample the pull requests' build uses, docs/dane.md B 4). What is kept by hand is always read from data/.
DATA = Path(os.environ.get("SEJMOMAT_DATA", "").strip() or config.DATA)

# The kinds kept as one document each, by name: data/<name>.json.
DOCUMENTS = ("mps", "clubs", "committees", "past_terms", "rcl", "consultations", "committee_sittings", "processes",
             "vetoes", "proceedings", "questions")


def is_sample():
    """Whether the files are the sample (tools/sample_data.py marks it): a part of the term, so what we keep by hand
    may ask about votes it does not hold."""
    return not DATABASE and (DATA / "_sample.json").exists()


def _db():
    return database.reader(DATABASE)


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _write_json(path, obj):
    _write_text(path, database.dumps(obj))


def _write_db(write, *args):
    """One write in one transaction. Notes when the data last changed (a write that changes nothing returns False), and
    keeps what it changed (database.keep_history)."""
    con = database.writer(DATABASE)
    with database.transaction(con):
        before = database.unit(con, write, args)
        if write(con, *args) is not False:
            # to the microsecond: one entry may change twice in a second, and each version must stay apart
            at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
            if before is None or any(database.keep_history(con, before, database.unit(con, write, args), at).values()):
                database.set_meta(con, "changed", now())


# ------------------------------------------------------------------ for the fetch

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def missing_database():
    """Whether SEJMOMAT_DB names a database that is not there yet."""
    return bool(DATABASE) and not Path(DATABASE).exists()


def start_database(since):
    """A new one, holding the term only from the day `since`: never built from (database.Incomplete)."""
    database.start_partial(DATABASE, since)


def partial_since():
    """The day a partial database starts from; None for a complete one and for the files. The fetch asks this first:
    it lets this process open a partial one."""
    database.partial_allowed = True
    return database.get_meta(_db(), "partial") if DATABASE else None


def write_raw(kind, records):
    """The Sejm's own records, {key: as the API gave it}. Not a change to the data the site is built from."""
    if DATABASE and records:
        con = database.writer(DATABASE)
        with database.transaction(con):
            database.write_raw(con, kind, records, now())


def lacks_raw(kind):
    """A test of whether a key has no record of this kind yet ("72/": none that starts so); never, with the files."""
    if not DATABASE:
        return lambda key: False
    held = database.raw_keys(_db(), kind)
    held |= {k[:k.rindex("/") + 1] for k in held if "/" in k}
    return lambda key: str(key) not in held


def new_fields(since):
    """[(kind, field)] the Sejm's records have gained since a time (`now`)."""
    return database.new_fields(_db(), since) if DATABASE else []


# ------------------------------------------------------------------ the lists kept whole

def document(name, default=None):
    """One of DOCUMENTS as stored, or `default` when there is none yet."""
    if name not in DOCUMENTS:
        raise KeyError(name)
    if DATABASE:
        got = database.document(_db(), name)
        return default if got is None else got
    path = DATA / f"{name}.json"
    return _json(path) if path.exists() else default


def write_document(name, obj):
    if name not in DOCUMENTS:
        raise KeyError(name)
    if DATABASE:
        return _write_db(database.write_document, name, obj)
    _write_json(DATA / f"{name}.json", obj)


# ------------------------------------------------------------------ votes

def sittings():
    """Every sitting's votes, {"sitting": N, "votings": [...]}, in the order of the sittings."""
    if DATABASE:
        return database.sittings(_db())
    return [_json(p) for p in sorted((DATA / "votings").glob("*.json"), key=lambda p: int(p.stem))]


def sitting_numbers():
    if DATABASE:
        return database.sitting_numbers(_db())
    return sorted(int(p.stem) for p in (DATA / "votings").glob("*.json"))


def write_sitting(data):
    if DATABASE:
        return _write_db(database.write_sitting, data)
    _write_json(DATA / "votings" / f"{data['sitting']}.json", data)


# ------------------------------------------------------------------ transcripts

def speech_days():
    """Every stored sitting day's transcript ({"date", "sitting", "day", "statements", ...}), oldest first."""
    if DATABASE:
        return database.speech_days(_db())
    return [_json(p) for p in sorted((DATA / "speeches").glob("*.json"))]


def speech_days_on(day):
    """The transcripts of one date: two when it belongs to two sittings (5 December 2025), in the order of the sittings."""
    if DATABASE:
        return database.speech_days(_db(), date=day)
    return sorted((_json(p) for p in (DATA / "speeches").glob(f"{day}*.json")), key=lambda d: d["sitting"])


def speech_dates():
    if DATABASE:
        return database.speech_dates(_db())
    return sorted({p.stem[:10] for p in (DATA / "speeches").glob("*.json")})


def speech_day(day, sitting):
    """A sitting's transcript of one day, or None."""
    if DATABASE:
        return database.speech_day(_db(), day, sitting)
    for path in (DATA / "speeches").glob(f"{day}*.json"):
        if (data := _json(path))["sitting"] == sitting:
            return data
    return None


def search(query, prints=False, limit=20, **filters):
    """Speeches or prints matching what a reader typed (sejmomat/search.py), best first; `filters`: mp, since, until.
    Only in the database."""
    if not DATABASE:
        raise RuntimeError("search needs the database: set SEJMOMAT_DB")
    return database.search(_db(), searching.match(query), "print" if prints else "speech", limit, **filters)


def changes(since, until="9999"):
    """What the fetch changed between two moments (UTC, ISO): a few lines (database.report). Only in the database."""
    if not DATABASE:
        raise RuntimeError("the history is kept only in the database: set SEJMOMAT_DB")
    return database.report(_db(), since, until)


def as_of(kind, key, entry, at):
    """An entry as it was at a moment (database.as_of): JSON or text, None if there was none."""
    if not DATABASE:
        raise RuntimeError("the history is kept only in the database: set SEJMOMAT_DB")
    return database.as_of(_db(), kind, key, entry, at)


def search_count(query, prints=False, **filters):
    if not DATABASE:
        raise RuntimeError("search needs the database: set SEJMOMAT_DB")
    return database.search_count(_db(), searching.match(query), "print" if prints else "speech", **filters)


def write_speech_day(data):
    if DATABASE:
        return _write_db(database.write_speech_day, data)
    # a date can belong to two sittings (5 December 2025: 46 and 47): <date>.json is the later one's, <date>-46.json the other's
    folder, day, sitting = DATA / "speeches", data["date"], data["sitting"]
    path = folder / f"{day}.json"
    if path.exists() and (there := _json(path)["sitting"]) != sitting:
        if there > sitting:
            path = folder / f"{day}-{sitting}.json"
        else:
            path.replace(folder / f"{day}-{there}.json")
    _write_json(path, data)


# ------------------------------------------------------------------ prints

def _print_path(num, suffix):
    return DATA / "prints" / f"{num}{suffix}"


def print_numbers():
    """The number of every print with a stored record, in the Sejm's order ("12", "12-A", "13", ...)."""
    numbers = database.print_numbers(_db()) if DATABASE else (
        p.stem for p in (DATA / "prints").glob("*.json") if not p.stem.startswith("_") and "." not in p.stem)
    return sorted(numbers, key=lambda n: (int(n.split("-")[0]), n))


def print_meta(num):
    """A print's record from the API, or None."""
    if DATABASE:
        return database.print_meta(_db(), num)
    path = _print_path(num, ".json")
    return _json(path) if path.exists() else None


def print_text(num):
    """A print's text (read from its PDF, OCR for scans), or None."""
    if DATABASE:
        return database.print_text(_db(), num)
    path = _print_path(num, ".txt")
    return path.read_text(encoding="utf-8") if path.exists() else None


def print_size(num):
    """The size of a print's text in bytes (UTF-8), 0 without one."""
    if DATABASE:
        return database.print_size(_db(), num)
    path = _print_path(num, ".txt")
    return path.stat().st_size if path.exists() else 0


def print_docx(num):
    """The paragraphs of a print's .docx (Senate resolutions: [{"level", "text"}, ...]), or None."""
    if DATABASE:
        return database.print_docx(_db(), num)
    path = _print_path(num, ".docx.json")
    return _json(path) if path.exists() else None


def write_print(num, meta):
    """A print's record. Its text and paragraphs come after it."""
    if DATABASE:
        return _write_db(database.write_print, num, meta)
    _write_json(_print_path(num, ".json"), meta)


def write_print_text(num, text):
    if DATABASE:
        return _write_db(database.write_print_text, num, text)
    _write_text(_print_path(num, ".txt"), text)


def write_print_docx(num, paragraphs):
    if DATABASE:
        return _write_db(database.write_print_docx, num, paragraphs)
    _write_json(_print_path(num, ".docx.json"), paragraphs)


def print_text_numbers():
    """The prints whose text is stored, in no order."""
    if DATABASE:
        return database.print_text_numbers(_db())
    return [p.stem for p in (DATA / "prints").glob("*.txt")]


def missing_prints():
    """Print numbers tried that the Sejm does not have."""
    if DATABASE:
        return database.missing_prints(_db())
    path = _print_path("_missing", ".json")
    return _json(path) if path.exists() else []


def write_missing_prints(numbers):
    if DATABASE:
        return _write_db(database.write_missing_prints, sorted(numbers))
    _write_json(_print_path("_missing", ".json"), sorted(numbers))


# ------------------------------------------------------------------ the act as the Sejm passed it

def passed_text(root):
    """The act as the Sejm passed it, for the bill starting with print `root` (data/passed), or None."""
    if DATABASE:
        return database.passed_text(_db(), root)
    path = DATA / "passed" / f"{root}.txt"
    return path.read_text(encoding="utf-8") if path.exists() else None


def passed_meta(root):
    """Where that text came from ({"url": the Sejm's PDF, ...}), or None."""
    if DATABASE:
        return database.passed_meta(_db(), root)
    path = DATA / "passed" / f"{root}.json"
    return _json(path) if path.exists() else None


def write_passed(meta, text):
    if DATABASE:
        return _write_db(database.write_passed, meta, text)
    _write_json(DATA / "passed" / f"{meta['process']}.json", meta)
    _write_text(DATA / "passed" / f"{meta['process']}.txt", text)   # last: it is what says the act is held


def passed_roots():
    """The bills whose act as passed is stored."""
    if DATABASE:
        return database.passed_roots(_db())
    return sorted(p.stem for p in (DATA / "passed").glob("*.txt"))


# ------------------------------------------------------------------ acts in force (ELI)

def _act_base(eli_id):
    return DATA / "acts" / eli_id.replace("/", "-")


def act_text(eli_id):
    """The consolidated text of an act in force ("DU/2026/524"), or None if not fetched."""
    if DATABASE:
        return database.act_text(_db(), eli_id)
    path = _act_base(eli_id).with_suffix(".txt")
    return path.read_text(encoding="utf-8") if path.exists() else None


def act_meta(eli_id):
    """Its record ({} when only the text is stored), or None if not fetched."""
    if DATABASE:
        return database.act_meta(_db(), eli_id)
    base = _act_base(eli_id)
    if not base.with_suffix(".txt").exists():
        return None
    meta = base.with_suffix(".json")
    return _json(meta) if meta.exists() else {}


def act_version(eli_id):
    """A short hash that changes whenever the act's stored text or record does ("-" parts when not fetched)."""
    if DATABASE:
        return database.act_version(_db(), eli_id)
    base = _act_base(eli_id)
    return database.act_hash(*(path.read_bytes() if path.exists() else None
                               for path in (base.with_suffix(".txt"), base.with_suffix(".json"))))


def write_act(eli_id, meta, text):
    if DATABASE:
        return _write_db(database.write_act, eli_id, meta, text)
    _write_json(_act_base(eli_id).with_suffix(".json"), meta)
    _write_text(_act_base(eli_id).with_suffix(".txt"), text)   # last, as write_passed


def act_ids():
    """The acts whose text is stored."""
    if DATABASE:
        return database.act_ids(_db())
    return sorted(p.stem.replace("-", "/") for p in (DATA / "acts").glob("*.txt") if not p.name.startswith("_"))


def acts_scanned():
    """The `fingerprint` at the last completed search for newly cited acts, or None."""
    if DATABASE:
        got = database.get_meta(_db(), "acts_scanned")
    else:
        path = DATA / "acts" / "_scanned.txt"
        got = path.read_text() if path.exists() else None
    return got.strip() if got is not None else None


def write_acts_scanned(state):
    if DATABASE:
        con = database.writer(DATABASE)   # a note of the fetch's own, not a change to the data
        with database.transaction(con):
            database.set_meta(con, "acts_scanned", state + "\n")
        return
    _write_text(DATA / "acts" / "_scanned.txt", state + "\n")


def fingerprint():
    """Of the votes and of which print texts are stored: the same for the same data, in files or in the database."""
    digest = hashlib.sha256()
    for data in sorted(sittings(), key=lambda d: f"{d['sitting']}.json"):
        digest.update(f"{data['sitting']}.json".encode())
        digest.update(database.dumps(data).encode())
    for name in sorted(f"{n}.txt" for n in print_text_numbers()):
        digest.update(name.encode())
    return digest.hexdigest()
