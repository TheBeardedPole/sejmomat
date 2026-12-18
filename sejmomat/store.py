"""The data layer (docs/dane.md, part B 3): the one place the site's code reads the Sejm's data from.

Everything `python -m sejmomat fetch` writes is read through these functions: the MPs, clubs and committees, the
votes, prints and their texts, the acts in force, the acts as passed, the transcripts, committee meetings, agendas,
questions, processes, vetoes, earlier terms, RCL numbers and consultations. They read the JSON and text files in
data/, or, when SEJMOMAT_DB names one, the SQLite database (sejmomat/database.py); a build from either must give the
same site.

What we write or collected by hand (data/ai/, kompas*, tags, parties, interests, seating, schools, survey, election,
geo, districts, social) stays in git and is read where it is used. The fetch itself (fetch.py and each module's
fetch()) still writes and reads the files; it moves to the database in stage 3.
"""
import json
import os

from . import database
from .config import ACTS, DATA

DATABASE = os.environ.get("SEJMOMAT_DB", "").strip()   # unset: the files

# The kinds kept as one document each, by name: data/<name>.json.
DOCUMENTS = ("mps", "clubs", "committees", "past_terms", "rcl", "consultations", "committee_sittings", "processes",
             "vetoes", "proceedings", "questions")


def _db():
    return database.reader(DATABASE)


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def document(name, default=None):
    """One of DOCUMENTS as stored, or `default` when there is none yet."""
    if name not in DOCUMENTS:
        raise KeyError(name)
    if DATABASE:
        got = database.document(_db(), name)
        return default if got is None else got
    path = DATA / f"{name}.json"
    return _json(path) if path.exists() else default


# ------------------------------------------------------------------ votes

def sittings():
    """Every sitting's votes, {"sitting": N, "votings": [...]}, in the order of the sittings."""
    if DATABASE:
        return database.sittings(_db())
    return [_json(p) for p in sorted((DATA / "votings").glob("*.json"), key=lambda p: int(p.stem))]


# ------------------------------------------------------------------ transcripts

def speech_days():
    """Every stored sitting day's transcript ({"date", "sitting", "day", "statements", ...}), oldest first."""
    if DATABASE:
        return database.speech_days(_db())
    return [_json(p) for p in sorted((DATA / "speeches").glob("*.json"))]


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


# ------------------------------------------------------------------ acts in force (ELI)

def _act_base(eli_id):
    return ACTS / eli_id.replace("/", "-")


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
