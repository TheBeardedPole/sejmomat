"""The Sejm's data in SQLite (docs/dane.md, part B 2; the tables: sejmomat/schema.sql).

The only module with SQL for it. Readers go through sejmomat/store.py, which uses this one when SEJMOMAT_DB names a
database. Every record is written and read back in the shape it has in data/*.json, so the two can be compared
(tools/import_json.py, tools/export_json.py).

Nothing is dropped silently: a record with a field the schema does not know stops the write (Unknown), and a link to
an MP, club, sitting or print that is not there fails the transaction. A database counts as holding the data only
once the import has checked it and marked it complete; until then reading it is refused (Incomplete), so a site is
never built from an empty or half-filled one. Only the fetch may open a partial one, which it started itself.
"""
import hashlib
import json
import os
import re
import sqlite3
import threading
import zlib
from contextlib import contextmanager
from itertools import groupby
from operator import itemgetter
from pathlib import Path

from . import search as searching
from .config import TERM

VERSION = 5
SCHEMA = Path(__file__).with_name("schema.sql")


class Unknown(ValueError):
    """A record has a field the schema has no place for."""


class Incomplete(RuntimeError):
    """The database has not been filled and checked by tools/import_json.py."""


def dumps(obj):
    """JSON as data/ holds it."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


# ------------------------------------------------------------------ connections

def create(path):
    """A new, empty database. Not readable through `reader` until `mark_complete`."""
    if Path(path).exists():
        raise FileExistsError(path)
    con = _open(f"file:{Path(path).resolve()}?mode=rwc")
    con.executescript(SCHEMA.read_text(encoding="utf-8"))
    return con


def _open(uri):
    con = sqlite3.connect(uri, uri=True, isolation_level=None, timeout=60)
    con.execute("PRAGMA foreign_keys = ON")
    return con


_connections = {}
partial_allowed = False   # set by the fetch alone


def start_partial(path, since):
    """A new database that only the fetch may use: it holds the term from the day `since`, not the whole."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = create(path)
    set_meta(con, "partial", since)
    con.execute("PRAGMA journal_mode = WAL")
    con.close()


def _connection(path, mode):
    """A connection to a complete database, one per process, thread and mode."""
    key = (os.getpid(), threading.get_ident(), str(path), mode)
    if key not in _connections:
        if not Path(path).exists():
            raise Incomplete(f"no database at {path}")
        con = _open(f"file:{Path(path).resolve()}?mode={mode}")
        _check_version(con, path)
        if get_meta(con, "complete") is None and not (partial_allowed and get_meta(con, "partial")):
            con.close()
            raise Incomplete(f"{path} is not marked complete: fill it with tools/import_json.py")
        _connections[key] = con
    return _connections[key]


def reader(path):
    return _connection(path, "ro")


def writer(path):
    """Writes go in a `transaction`; another thread's or process's is waited for (a minute at most)."""
    return _connection(path, "rw")


def _check_version(con, path):
    got = con.execute("PRAGMA user_version").fetchone()[0]
    if got != VERSION:
        raise Incomplete(f"{path} has schema version {got}, this code needs {VERSION}")


@contextmanager
def transaction(con):
    """All or nothing; foreign keys are checked at the end."""
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise


def get_meta(con, key):
    row = con.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def set_meta(con, key, value):
    con.execute("INSERT INTO meta VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))


def mark_complete(con, note):
    set_meta(con, "complete", dumps(note))


# ------------------------------------------------------------------ records

class Record:
    """How a JSON record maps to a table's columns. `fields`: "key" or "key=column", then a type: none as it is,
    ":bool", ":json" (a list or object kept as text); "?" at the end: left out of the record when NULL. Fields are
    in the record's own order."""

    def __init__(self, table, keys, fields):
        self.table, self.keys, self.fields = table, keys.split(), []
        for f in fields.split():
            optional = f.endswith("?")
            f, _, kind = f.rstrip("?").partition(":")
            key, _, column = f.partition("=")
            self.fields.append((key, column or key, kind, optional))
        self.names = {f[0] for f in self.fields}
        self.columns = ", ".join(f[1] for f in self.fields)
        every = [*self.keys, *(f[1] for f in self.fields)]
        self.sql = f"INSERT INTO {table} ({', '.join(every)}) VALUES ({', '.join('?' * len(every))})"

    def row(self, keys, rec, apart=()):
        """The values for `sql`. `apart`: fields the caller stores elsewhere."""
        unknown = rec.keys() - self.names - set(apart)
        if unknown:
            raise Unknown(f"{self.table}: no column for {sorted(unknown)}")
        out = list(keys)
        for key, _, kind, optional in self.fields:
            if key not in rec:
                if not optional:
                    raise Unknown(f"{self.table}: no {key!r} in {dumps(rec)[:200]}")
                out.append(None)
                continue
            v = rec[key]
            if v is None and optional:
                raise Unknown(f"{self.table}: {key!r} is null, which would read back as missing")
            if kind == "json":
                v = dumps(v)
            elif kind == "bool":
                if v is not None and not isinstance(v, bool):
                    raise Unknown(f"{self.table}: {key!r} is {v!r}, not true or false")
                v = None if v is None else int(v)
            elif isinstance(v, (bool, float, list, dict)):
                raise Unknown(f"{self.table}: {key!r} is {v!r}, not text or a whole number")
            out.append(v)
        return out

    def record(self, values):
        out = {}
        for (key, _, kind, optional), v in zip(self.fields, values):
            if v is None and optional:
                continue
            out[key] = json.loads(v) if kind == "json" else bool(v) if kind == "bool" and v is not None else v
        return out


MP = Record("mp", "term pos", "id firstLastName=name lastName=last_name club active:bool districtName=district_name "
            "districtNum=district voivodeship birthDate=birth_date educationLevel=education profession "
            "numberOfVotes=votes_won oathDate=oath_date mandateExpiryDate=mandate_end inactiveCause=inactive_cause "
            "waiverDesc=waiver")
COMMITTEE = Record("committee", "term pos", "code name type")
MEMBER = Record("committee_member", "term committee pos", "id=mp function")
MEETING = Record("committee_meeting", "term committee pos", "num date start end=finish status closed:bool remote:bool "
                 "joint:json agenda:json prints:json video stream transcript:bool")
PROCEEDING = Record("proceeding", "term pos", "number title dates:json current:bool agenda? schedule?")
VOTE = Record("vote", "term sitting", "votingNumber=number date sittingDay=day kind? title? topic? description? "
              "majorityType=majority_type? majorityVotes=majority_votes? yes? no? abstain? "
              "notParticipating=not_participating? totalVoted=total_voted?")
DAY = Record("speech_day", "term", "date sitting day? videos:json")
SPEECH = Record("speech", "term date sitting", "num mp name function start end=finish unspoken:bool rapporteur:bool point "
                "agenda:json prints:json text")
PRINT = Record("print", "term", "number title documentDate=date processPrint=process:json attachments:json changeDate=changed?")
PROCESS = Record("process", "term pos", "number title type submitted changed closed passed:bool urgency description "
                 "prints:json")
STAGE = Record("process_stage", "term process pos", "date name decision committee depth")
RCL = Record("rcl", "term process pos", "num link")
CONSULTATION = Record("consultation", "term print pos", "number start end=finish results:bool")
VETO = Record("veto", "term pos", "number title date process law_date law pages paragraphs:json")
ACT = Record("act", "", "ELI=eli title type status announcementDate=announced references=refs:json")
QUESTION = Record("question", "term kind pos", "num title to=recipients:json received sent late:json web")
REPLY = Record("question_reply", "term kind num pos", "date from=author prolongation:bool")


def _clear(con, *tables):
    for t in tables:
        con.execute(f"DELETE FROM {t} WHERE term = ?", (TERM,))


def _read(con, record, where="", args=(), order="pos", extra=""):
    """(the extra columns' values, the record) for each row of this term."""
    n = len(extra.split(",")) if extra else 0
    for r in con.execute(f"SELECT {extra + ', ' if extra else ''}{record.columns} FROM {record.table} "
                         f"WHERE term = ?{' AND ' + where if where else ''} ORDER BY {order}", (TERM, *args)):
        yield r[:n], record.record(r[n:])


# ------------------------------------------------------------------ documents (data/<name>.json)
# Each is a list the Sejm gives whole, so it is replaced whole, in one transaction. `write` takes what the JSON file
# holds; `read` gives the same back, or None when it was never written.

def _club_seen(con, ids):
    con.executemany("INSERT OR IGNORE INTO club (term, id) VALUES (?, ?)", [(TERM, i) for i in ids if i is not None])


def _write_clubs(con, clubs):
    con.execute("UPDATE club SET pos = NULL WHERE term = ?", (TERM,))   # one that ended stays, for its ballots
    for pos, c in enumerate(clubs):
        if c.keys() != {"id", "name"}:
            raise Unknown(f"club: {sorted(c)}")
        con.execute("INSERT INTO club (term, id, name, pos) VALUES (?, ?, ?, ?) ON CONFLICT (term, id) "
                    "DO UPDATE SET name = excluded.name, pos = excluded.pos", (TERM, c["id"], c["name"], pos))


def _read_clubs(con):
    return [{"id": i, "name": n} for i, n in con.execute(
        "SELECT id, name FROM club WHERE term = ? AND pos IS NOT NULL ORDER BY pos", (TERM,))]


def _write_mps(con, mps):
    _club_seen(con, {m.get("club") for m in mps})
    _clear(con, "mp")
    con.executemany(MP.sql, [MP.row((TERM, i), m) for i, m in enumerate(mps)])


def _read_mps(con):
    return [m for _, m in _read(con, MP)]


def _write_committees(con, committees):
    _clear(con, "committee_member", "committee")
    for pos, c in enumerate(committees):
        con.execute(COMMITTEE.sql, COMMITTEE.row((TERM, pos), c, ("members",)))
        con.executemany(MEMBER.sql, [MEMBER.row((TERM, c["code"], i), m) for i, m in enumerate(c["members"])])


def _read_committees(con):
    members = {}
    for (code,), m in _read(con, MEMBER, extra="committee", order="committee, pos"):
        members.setdefault(code, []).append(m)
    return [{**c, "members": members.get(c["code"], [])} for _, c in _read(con, COMMITTEE)]


def _write_past_terms(con, terms):
    con.execute("DELETE FROM past_mp")
    con.execute("DELETE FROM past_term")
    for pos, (term, people) in enumerate(terms.items()):
        con.execute("INSERT INTO past_term VALUES (?, ?)", (int(term), pos))
        con.executemany("INSERT INTO past_mp VALUES (?, ?, ?, ?)",
                        [(int(term), i, name, born) for i, (name, born) in enumerate(people)])


def _read_past_terms(con):
    out = {str(t): [] for t, in con.execute("SELECT term FROM past_term ORDER BY pos")}
    for term, name, born in con.execute("SELECT term, name, birth_date FROM past_mp ORDER BY term, pos"):
        out[str(term)].append([name, born])
    return out


def _write_rcl(con, known):
    _clear(con, "rcl")
    con.executemany(RCL.sql, [RCL.row((TERM, process, i), v or {"num": None, "link": None})
                              for i, (process, v) in enumerate(known.items())])


def _read_rcl(con):
    return {process: r if r["num"] is not None else None for (process,), r in _read(con, RCL, extra="process")}


def _write_consultations(con, keep):
    _clear(con, "consultation")
    con.executemany(CONSULTATION.sql, [CONSULTATION.row((TERM, num, i), v) for i, (num, v) in enumerate(keep.items())])


def _read_consultations(con):
    return {num: r for (num,), r in _read(con, CONSULTATION, extra="print")}


def _write_committee_sittings(con, meetings):
    _clear(con, "committee_meeting", "committee_list")
    for pos, (code, listed) in enumerate(meetings.items()):
        con.execute("INSERT INTO committee_list VALUES (?, ?, ?)", (TERM, code, pos))
        con.executemany(MEETING.sql, [MEETING.row((TERM, code, i), m) for i, m in enumerate(listed)])


def _read_committee_sittings(con):
    out = {c: [] for c, in con.execute("SELECT committee FROM committee_list WHERE term = ? ORDER BY pos", (TERM,))}
    for (code,), m in _read(con, MEETING, extra="committee", order="committee, pos"):
        out[code].append(m)
    return out


def _write_processes(con, processes):
    _clear(con, "process_stage", "process")
    for pos, (number, p) in enumerate(processes.items()):
        if number != p["number"]:
            raise Unknown(f"process {number} is listed as {p['number']}")
        con.execute(PROCESS.sql, PROCESS.row((TERM, pos), p, ("stages",)))
        con.executemany(STAGE.sql, [STAGE.row((TERM, number, i), s) for i, s in enumerate(p["stages"])])


def _read_processes(con):
    stages = {}
    for (number,), s in _read(con, STAGE, extra="process", order="process, pos"):
        stages.setdefault(number, []).append(s)
    return {p["number"]: {**p, "stages": stages.get(p["number"], [])} for _, p in _read(con, PROCESS)}


def _write_vetoes(con, vetoes):
    _clear(con, "veto")
    for pos, (number, v) in enumerate(vetoes.items()):
        if number != v["number"]:
            raise Unknown(f"veto {number} is listed as {v['number']}")
        con.execute(VETO.sql, VETO.row((TERM, pos), v))


def _read_vetoes(con):
    return {v["number"]: v for _, v in _read(con, VETO)}


def _write_proceedings(con, proceedings):
    _clear(con, "proceeding")
    con.executemany(PROCEEDING.sql, [PROCEEDING.row((TERM, i), p) for i, p in enumerate(proceedings)])


def _read_proceedings(con):
    return [p for _, p in _read(con, PROCEEDING)]


QUESTION_KINDS = ("interpellations", "writtenQuestions")


def _write_questions(con, questions):
    if tuple(questions) != QUESTION_KINDS:
        raise Unknown(f"questions: {list(questions)}")
    _clear(con, "question_reply", "question_author", "question")
    for kind, listed in questions.items():
        con.executemany(QUESTION.sql, (QUESTION.row((TERM, kind, i), q, ("from", "replies")) for i, q in enumerate(listed)))
        con.executemany("INSERT INTO question_author VALUES (?, ?, ?, ?, ?)",
                        ((TERM, kind, q["num"], i, mp) for q in listed for i, mp in enumerate(q["from"])))
        con.executemany(REPLY.sql, (REPLY.row((TERM, kind, q["num"], i), r) for q in listed for i, r in enumerate(q["replies"])))


def _read_questions(con):
    authors, replies, out = {}, {}, {k: [] for k in QUESTION_KINDS}
    for kind, num, mp in con.execute("SELECT kind, num, mp FROM question_author WHERE term = ? ORDER BY kind, num, pos", (TERM,)):
        authors.setdefault((kind, num), []).append(mp)
    for key, r in _read(con, REPLY, extra="kind, num", order="kind, num, pos"):
        replies.setdefault(key, []).append(r)
    for (kind,), q in _read(con, QUESTION, extra="kind", order="kind, pos"):
        key = (kind, q["num"])
        out[kind].append({"num": q["num"], "title": q["title"], "from": authors.get(key, []), "to": q["to"],
                          "received": q["received"], "sent": q["sent"], "late": q["late"],
                          "replies": replies.get(key, []), "web": q["web"]})
    return out


DOCUMENTS = {   # in an order that fills what others refer to first
    "clubs": (_write_clubs, _read_clubs),
    "mps": (_write_mps, _read_mps),
    "committees": (_write_committees, _read_committees),
    "past_terms": (_write_past_terms, _read_past_terms),
    "rcl": (_write_rcl, _read_rcl),
    "consultations": (_write_consultations, _read_consultations),
    "committee_sittings": (_write_committee_sittings, _read_committee_sittings),
    "processes": (_write_processes, _read_processes),
    "vetoes": (_write_vetoes, _read_vetoes),
    "proceedings": (_write_proceedings, _read_proceedings),
    "questions": (_write_questions, _read_questions),
}


def write_document(con, name, obj):
    """Returns whether anything changed; an unchanged list is left alone."""
    old = document(con, name)
    if old is not None and dumps(old) == dumps(obj):
        return False
    DOCUMENTS[name][0](con, obj)
    set_meta(con, f"document:{name}", "stored")
    return True


def document(con, name):
    return DOCUMENTS[name][1](con) if get_meta(con, f"document:{name}") else None


# ------------------------------------------------------------------ votes

def write_sitting(con, data):
    """One sitting's votes with their ballots ({"sitting", "votings"}), replacing what was held. Returns whether
    anything changed."""
    if data.keys() != {"sitting", "votings"}:
        raise Unknown(f"sitting: {sorted(data)}")
    s = data["sitting"]
    old = sittings(con, s)
    if old and dumps(old[0]) == dumps(data):
        return False
    con.execute("INSERT INTO sitting VALUES (?, ?, 1) ON CONFLICT DO UPDATE SET votes_fetched = 1", (TERM, s))
    con.execute("DELETE FROM ballot WHERE term = ? AND sitting = ?", (TERM, s))
    con.execute("DELETE FROM vote WHERE term = ? AND sitting = ?", (TERM, s))
    _club_seen(con, {c for v in data["votings"] for c in v["ballots"]})
    for v in data["votings"]:
        con.execute(VOTE.sql, VOTE.row((TERM, s), v, ("ballots",)))
        flat = [(mp, club, choice) for club, groups in v["ballots"].items() for choice, mps in groups.items() for mp in mps]
        if not all(groups and all(groups.values()) for groups in v["ballots"].values()):
            raise Unknown(f"vote {s}/{v['votingNumber']}: an empty group of ballots")
        con.executemany("INSERT INTO ballot VALUES (?, ?, ?, ?, ?, ?, ?)",
                        [(TERM, s, v["votingNumber"], i, *b) for i, b in enumerate(flat)])
    return True


def sitting_numbers(con):
    return [s for s, in con.execute("SELECT number FROM sitting WHERE term = ? AND votes_fetched ORDER BY number", (TERM,))]


def sittings(con, only=None):
    """Every sitting's votes, in the order of the sittings; or the `only` one's."""
    ballots = {}
    which, args = ("AND sitting = ?", (TERM, only)) if only is not None else ("", (TERM,))
    rows = con.execute(f"SELECT sitting, vote, club, choice, mp FROM ballot WHERE term = ? {which} ORDER BY sitting, vote, pos", args)
    for (s, n, club, choice), group in groupby(rows, itemgetter(0, 1, 2, 3)):
        ballots.setdefault((s, n), {}).setdefault(club, {})[choice] = [r[4] for r in group]
    votes = {s: [] for s in sitting_numbers(con) if only in (None, s)}
    for (s,), v in _read(con, VOTE, which[4:], args[1:], "sitting, number", "sitting"):
        votes[s].append({**v, "ballots": ballots.get((s, v["votingNumber"]), {})})
    return [{"sitting": s, "votings": vs} for s, vs in votes.items()]


# ------------------------------------------------------------------ transcripts

def write_speech_day(con, day):
    """Returns whether anything changed."""
    if (old := speech_day(con, day["date"], day["sitting"])) is not None and old == day:
        return False
    con.execute("INSERT OR IGNORE INTO sitting VALUES (?, ?, 0)", (TERM, day["sitting"]))
    key = (TERM, day["date"], day["sitting"])
    of_day = "FROM speech WHERE term = ? AND date = ? AND sitting = ?"
    con.execute(f"DELETE FROM speech_search WHERE rowid IN (SELECT rowid {of_day})", key)
    con.execute(f"DELETE {of_day}", key)
    con.execute("DELETE FROM speech_day WHERE term = ? AND date = ? AND sitting = ?", key)
    con.execute(DAY.sql, DAY.row((TERM,), day, ("statements",)))
    con.executemany(SPEECH.sql, [SPEECH.row(key, s) for s in day["statements"]])
    con.executemany("INSERT INTO speech_search (rowid, words) VALUES (?, ?)",
                    [(rowid, searching.words(text)) for rowid, text in con.execute(f"SELECT rowid, text {of_day}", key)])
    return True


def speech_dates(con):
    return [d for d, in con.execute("SELECT DISTINCT date FROM speech_day WHERE term = ? ORDER BY date", (TERM,))]


def speech_days(con, only=None, date=None):
    """Every stored sitting day, oldest first; or the `only` one (date, sitting); or those of one `date`."""
    which, args = ("date = ? AND sitting = ?", only) if only is not None else ("date = ?", (date,)) if date else ("", ())
    days = {(d["date"], d["sitting"]): {**d, "statements": []} for _, d in _read(con, DAY, which, args, "date, sitting")}
    for key, s in _read(con, SPEECH, which, args, "date, sitting, num", "date, sitting"):
        days[key]["statements"].append(s)
    return list(days.values())


def speech_day(con, day, sitting):
    return next(iter(speech_days(con, (day, sitting))), None)


# ------------------------------------------------------------------ prints

def write_print(con, num, meta):
    """A print's record; its text and .docx paragraphs are written after it."""
    if meta["number"] != num:
        raise Unknown(f"print {num} is recorded as {meta['number']}")
    con.execute(PRINT.sql.replace("INSERT", "INSERT OR REPLACE", 1), PRINT.row((TERM,), meta))


def write_print_text(con, num, text):
    of_print = "FROM print_text WHERE term = ? AND number = ?"
    con.execute(f"DELETE FROM print_search WHERE rowid IN (SELECT rowid {of_print})", (TERM, num))
    con.execute(f"DELETE {of_print}", (TERM, num))
    con.execute("INSERT INTO print_text VALUES (?, ?, ?, ?)", (TERM, num, text, len(text.encode())))
    con.execute("INSERT INTO print_search (rowid, words) VALUES (last_insert_rowid(), ?)", (searching.words(text),))


def write_print_docx(con, num, paragraphs):
    con.execute("INSERT OR REPLACE INTO print_docx VALUES (?, ?, ?)", (TERM, num, dumps(paragraphs)))


def print_text_numbers(con):
    return [n for n, in con.execute("SELECT number FROM print_text WHERE term = ?", (TERM,))]


def _one(con, sql, *args):
    row = con.execute(sql, args).fetchone()
    return row[0] if row else None


def print_numbers(con):
    return [n for n, in con.execute("SELECT number FROM print WHERE term = ?", (TERM,))]


def print_meta(con, num):
    return next((p for _, p in _read(con, PRINT, "number = ?", (str(num),), "number")), None)


def print_text(con, num):
    return _one(con, "SELECT text FROM print_text WHERE term = ? AND number = ?", TERM, str(num))


def print_size(con, num):
    return _one(con, "SELECT size FROM print_text WHERE term = ? AND number = ?", TERM, str(num)) or 0


def print_docx(con, num):
    got = _one(con, "SELECT paragraphs FROM print_docx WHERE term = ? AND number = ?", TERM, str(num))
    return json.loads(got) if got is not None else None


def write_missing_prints(con, numbers):
    """Returns whether anything changed."""
    if sorted(numbers) == missing_prints(con):
        return False
    _clear(con, "print_missing")
    con.executemany("INSERT INTO print_missing VALUES (?, ?)", [(TERM, n) for n in numbers])
    return True


def missing_prints(con):
    return [n for n, in con.execute("SELECT number FROM print_missing WHERE term = ? ORDER BY number", (TERM,))]


# ------------------------------------------------------------------ acts

def write_passed(con, meta, text):
    if meta.keys() != {"process", "url"}:
        raise Unknown(f"passed act: {sorted(meta)}")
    con.execute("INSERT OR REPLACE INTO passed_act VALUES (?, ?, ?, ?)", (TERM, meta["process"], meta["url"], text))


def passed_text(con, root):
    return _one(con, "SELECT text FROM passed_act WHERE term = ? AND process = ?", TERM, str(root))


def passed_meta(con, root):
    row = con.execute("SELECT process, url FROM passed_act WHERE term = ? AND process = ?", (TERM, str(root))).fetchone()
    return {"process": row[0], "url": row[1]} if row else None


def passed_roots(con):
    return [r for r, in con.execute("SELECT process FROM passed_act WHERE term = ? ORDER BY process", (TERM,))]


def write_act(con, eli, meta, text):
    """An act in force; `meta` None when only its text is held."""
    if meta is not None and meta["ELI"] != eli:
        raise Unknown(f"act {eli} is recorded as {meta['ELI']}")
    values = ACT.row((), meta) if meta is not None else [eli, None, None, None, None, None]
    version = act_hash(text.encode(), dumps(meta).encode() if meta is not None else None)
    con.execute(f"INSERT OR REPLACE INTO act ({ACT.columns}, has_record, text, version) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (*values, int(meta is not None), text, version))


def act_hash(text, record):
    """A short hash of an act's stored text and record (bytes; "-" for what is not held)."""
    h = hashlib.sha256()
    for part in (text, record):
        h.update(part if part is not None else b"-")
    return h.hexdigest()[:16]


def act_text(con, eli):
    return _one(con, "SELECT text FROM act WHERE eli = ?", eli)


def act_meta(con, eli):
    row = con.execute(f"SELECT has_record, {ACT.columns} FROM act WHERE eli = ?", (eli,)).fetchone()
    return None if row is None else ACT.record(row[1:]) if row[0] else {}


def act_version(con, eli):
    return _one(con, "SELECT version FROM act WHERE eli = ?", eli) or act_hash(None, None)


def act_ids(con):
    return [e for e, in con.execute("SELECT eli FROM act ORDER BY eli")]


# ------------------------------------------------------------------ the Sejm's own records

DATA_KEYS = {"references", "listVotes"}   # objects whose keys are data (kinds of reference, a list's places), not fields


def _fields(value, at=""):
    """Every field in a record: "title", "votes[].club"."""
    if isinstance(value, dict):
        for k, v in value.items():
            name = f"{at}.{k}" if at else k
            yield name
            for inner in v.values() if k in DATA_KEYS and isinstance(v, dict) else (v,):
                yield from _fields(inner, f"{name}.*" if inner is not v else name)
    elif isinstance(value, list):
        for v in value:
            yield from _fields(v, f"{at}[]")


def write_raw(con, kind, records, now):
    """Records of a kind as the API gave them, {key: record}. One held already is replaced only if it differs."""
    term, seen = 0 if kind == "act" else TERM, set()
    for key, record in records.items():
        body = zlib.compress(json.dumps(record, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode())
        if con.execute("INSERT INTO raw VALUES (?, ?, ?, ?, ?) ON CONFLICT (term, kind, key) DO UPDATE SET "
                       "changed = excluded.changed, body = excluded.body WHERE body <> excluded.body",
                       (term, kind, str(key), now, body)).rowcount:
            seen.update(_fields(record))
    con.executemany("INSERT OR IGNORE INTO raw_field VALUES (?, ?, ?)", [(kind, f, now) for f in sorted(seen)])


def raw(con, kind, key):
    body = _one(con, "SELECT body FROM raw WHERE term = ? AND kind = ? AND key = ?", 0 if kind == "act" else TERM, kind, str(key))
    return json.loads(zlib.decompress(body)) if body is not None else None


def raw_keys(con, kind):
    return {k for k, in con.execute("SELECT key FROM raw WHERE term = ? AND kind = ?", (0 if kind == "act" else TERM, kind))}


def new_fields(con, since):
    """Fields first seen from `since` on, in kinds already known the day before: the Sejm has added something (or a
    rare one has come up for the first time)."""
    return con.execute("SELECT kind, field FROM raw_field WHERE seen >= ? AND kind IN (SELECT kind FROM raw_field "
                       "GROUP BY kind HAVING MIN(seen) < ?) ORDER BY kind, field", (since, since[:10])).fetchall()


# ------------------------------------------------------------------ the data as files

# ------------------------------------------------------------------ full-text search (sejmomat/search.py)

def _search(kind, mp=None, since=None, until=None):
    """(FROM and WHERE, their arguments after the MATCH) for the speeches or the prints' texts."""
    if kind == "print":
        return ("FROM print_search JOIN print_text t ON t.rowid = print_search.rowid "
                "JOIN print p ON p.term = t.term AND p.number = t.number WHERE print_search MATCH ? AND t.term = ?"
                + (" AND p.date >= ?" if since else "") + (" AND p.date <= ?" if until else ""),
                [TERM, *(x for x in (since, until) if x)])
    where, args = ["speech_search MATCH ?", "s.term = ?"], [TERM]
    for cond, value in (("s.mp = ?", mp), ("s.date >= ?", since), ("s.date <= ?", until)):
        if value is not None:
            where.append(cond)
            args.append(value)
    return "FROM speech_search JOIN speech s ON s.rowid = speech_search.rowid WHERE " + " AND ".join(where), args


def search(con, match, kind="speech", limit=20, **filters):
    """The best matches first (bm25), then the latest: speeches {"date", "sitting", "num", "mp", "name", "function",
    "text"}, or prints {"number", "title", "date", "text"}."""
    sql, args = _search(kind, **filters)
    cols = ("p.number", "p.title", "p.date", "t.text") if kind == "print" else \
           ("s.date", "s.sitting", "s.num", "s.mp", "s.name", "s.function", "s.text")
    order = "rank, p.date DESC" if kind == "print" else "rank, s.date DESC"
    rows = con.execute(f"SELECT {', '.join(cols)} {sql} ORDER BY {order}" + (" LIMIT ?" if limit else ""),
                       [match, *args, *([limit] if limit else [])])
    keys = [c.split(".")[1] for c in cols]
    return [dict(zip(keys, r)) for r in rows]


def search_count(con, match, kind="speech", **filters):
    sql, args = _search(kind, **filters)
    return con.execute(f"SELECT COUNT(*) {sql}", [match, *args]).fetchone()[0]


def export(con):
    """(path in data/, its text) for every file the fetch keeps there: the database in the files' own shapes."""
    for name in DOCUMENTS:
        obj = document(con, name)
        if obj is not None:
            yield f"{name}.json", dumps(obj)
    for s in sittings(con):
        yield f"votings/{s['sitting']}.json", dumps(s)
    days = speech_days(con)
    last = {d["date"]: d["sitting"] for d in days}   # of two sittings on a date, the later has the plain name (store.py)
    for d in days:
        yield f"speeches/{d['date']}{'' if d['sitting'] == last[d['date']] else '-' + str(d['sitting'])}.json", dumps(d)
    for n in print_numbers(con):
        yield f"prints/{n}.json", dumps(print_meta(con, n))
        text, docx = print_text(con, n), print_docx(con, n)
        if text is not None:
            yield f"prints/{n}.txt", text
        if docx is not None:
            yield f"prints/{n}.docx.json", dumps(docx)
    yield "prints/_missing.json", dumps(missing_prints(con))
    for r in passed_roots(con):
        yield f"passed/{r}.json", dumps(passed_meta(con, r))
        yield f"passed/{r}.txt", passed_text(con, r)
    for e in act_ids(con):
        stem, meta = e.replace("/", "-"), act_meta(con, e)
        if meta:
            yield f"acts/{stem}.json", dumps(meta)
        yield f"acts/{stem}.txt", act_text(con, e)
    scanned = get_meta(con, "acts_scanned")
    if scanned is not None:
        yield "acts/_scanned.txt", scanned


# ------------------------------------------------------------------ what the fetch changed (table history)

ID_FIELDS = ("id", "number", "code", "num", "votingNumber")
SPLIT_FROM = 20   # a list of records this long in a list is kept entry by entry ("interpellations/123")


def _ident(item):
    if isinstance(item, dict) and item.get("number") == 0 and item.get("dates"):
        return f"0/{item['dates'][0]}"   # a sitting only planned (the calendar's number 0), by its first day
    return next((str(item[f]) for f in ID_FIELDS if isinstance(item, dict) and item.get(f) is not None), None)


def _split(value, at=""):
    """{entry: JSON} of a unit: a dict by its keys, a list of records by their ids, a long one inside them likewise."""
    out = {}
    if isinstance(value, dict):
        items = value.items()
    elif isinstance(value, list) and value and all(_ident(v) is not None for v in value) \
            and len({_ident(v) for v in value}) == len(value):
        items = ((_ident(v), v) for v in value)
    else:
        return {at: json.dumps(value, ensure_ascii=False, sort_keys=True)}
    for k, v in items:
        name = f"{at}/{k}" if at else str(k)
        if at == "" and isinstance(v, list) and len(v) >= SPLIT_FROM and all(_ident(x) is not None for x in v) \
                and len({_ident(x) for x in v}) == len(v):
            out.update(_split(v, name))
        else:
            out[name] = json.dumps(v, ensure_ascii=False, sort_keys=True)
    return out


def unit(con, write, args):
    """(kind, key, {entry: version}) of what a write replaces, as held now; None for writes with no history."""
    name = write.__name__
    if name == "write_document":
        return args[0], "", _split(document(con, args[0])) if document(con, args[0]) is not None else {}
    if name == "write_sitting":
        s = args[0]["sitting"]
        old = sittings(con, s)
        return "votings", str(s), _split(old[0]["votings"]) if old else {}
    if name == "write_speech_day":
        d = args[0]
        old = speech_day(con, d["date"], d["sitting"])
        if old is None:
            return "speeches", f"{d['date']}/{d['sitting']}", {}
        rest = {k: v for k, v in old.items() if k != "statements"}
        return "speeches", f"{d['date']}/{d['sitting']}", {**_split(rest), **_split(old["statements"], "statements")}
    if name in ("write_print", "write_print_text", "write_print_docx"):
        read = {"write_print": print_meta, "write_print_text": print_text, "write_print_docx": print_docx}[name]
        old = read(con, args[0])
        whole = old if isinstance(old, str) or old is None else json.dumps(old, ensure_ascii=False, sort_keys=True)
        return name[6:], str(args[0]), {} if whole is None else {"": whole}
    if name == "write_missing_prints":
        return "missing_prints", "", {"": json.dumps(missing_prints(con))}
    if name == "write_passed":
        root = args[0]["process"]
        meta, text = passed_meta(con, root), passed_text(con, root)
        return "passed", str(root), {k: v for k, v in (("meta", meta and json.dumps(meta, sort_keys=True)),
                                                        ("text", text)) if v is not None}
    if name == "write_act":
        meta = act_meta(con, args[0])
        text = act_text(con, args[0]) if args[0] in act_ids(con) else None
        return "act", args[0], {k: v for k, v in (("meta", meta and json.dumps(meta, sort_keys=True)),
                                                   ("text", text)) if v is not None}
    return None


def keep_history(con, before, after, now):
    """Notes what a write changed: the old version of each entry it changed or removed, and each one it added.
    Returns {"added", "changed", "removed"} counts."""
    kind, key, old = before
    new = after[2]
    rows, count = [], {"added": 0, "changed": 0, "removed": 0}
    if not old and new:   # a unit not held before (a new sitting): one row for all of it
        con.execute("INSERT OR REPLACE INTO history VALUES (?, ?, '', ?, NULL)", (kind, key, now))
        count["added"] = len(new)
        return count
    for entry in old.keys() | new.keys():
        was, now_is = old.get(entry), new.get(entry)
        if was == now_is:
            continue
        count["added" if was is None else "removed" if now_is is None else "changed"] += 1
        rows.append((kind, key, entry, now, None if was is None else zlib.compress(was.encode())))
    con.executemany("INSERT OR REPLACE INTO history VALUES (?, ?, ?, ?, ?)", rows)
    return count


def as_of(con, kind, key, entry, at):
    """An entry as it was at a moment (UTC, ISO): the text, or None if there was none then (or it is not held)."""
    if entry and con.execute("SELECT 1 FROM history WHERE kind = ? AND key = ? AND entry = '' AND body IS NULL AND "
                             "until > ?", (kind, str(key), at)).fetchone():
        return None   # the whole unit came later
    row = con.execute("SELECT body FROM history WHERE kind = ? AND key = ? AND entry = ? AND until > ? ORDER BY until "
                      "LIMIT 1", (kind, str(key), entry, at)).fetchone()
    if row is not None:
        return None if row[0] is None else zlib.decompress(row[0]).decode()
    return unit_entry(con, kind, key, entry)


def unit_entry(con, kind, key, entry):
    """An entry as held now."""
    write = {"votings": write_sitting, "speeches": write_speech_day, "print": write_print, "print_text": write_print_text,
             "print_docx": write_print_docx, "missing_prints": write_missing_prints, "passed": write_passed,
             "act": write_act}.get(kind, write_document)
    if write is write_document:
        args = (kind,)
    elif kind == "votings":
        args = ({"sitting": int(key)},)
    elif kind == "speeches":
        date, sitting = key.split("/")
        args = ({"date": date, "sitting": int(sitting)},)
    elif kind == "passed":
        args = ({"process": key},)
    else:
        args = (key,)
    return unit(con, write, args)[2].get(entry)


def changes(con, since, until):
    """What the fetch changed between two moments: [(kind, key, entry, until, "added"/"changed"/"removed", fields)],
    oldest first; `fields`: the top-level fields of a record that changed."""
    out = []
    for kind, key, entry, at, body in con.execute(
            "SELECT kind, key, entry, until, body FROM history WHERE until >= ? AND until < ? ORDER BY until, kind, key, "
            "entry", (since, until)):
        newer = con.execute("SELECT body FROM history WHERE kind = ? AND key = ? AND entry = ? AND until > ? ORDER BY "
                            "until LIMIT 1", (kind, key, entry, at)).fetchone()
        after = (None if newer[0] is None else zlib.decompress(newer[0]).decode()) if newer \
            else unit_entry(con, kind, key, entry)
        before = None if body is None else zlib.decompress(body).decode()
        if body is None and entry == "" and after is None:   # a unit added whole: its entries are its record
            after = "{}"
        what = "added" if before is None else "removed" if after is None else "changed"
        fields = []
        if what == "changed":
            try:
                a, b = json.loads(before), json.loads(after)
            except ValueError:
                a = b = None
            if isinstance(a, dict) and isinstance(b, dict):
                fields = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k) or (k in a) != (k in b))
        out.append((kind, key, entry, at, what, fields))
    return out


def report(con, since, until, most=8):
    """What the fetch changed between two moments, in a few lines: per kind and unit, the entries added, changed (with
    the fields) and removed."""
    groups, total = {}, {"added": 0, "changed": 0, "removed": 0}
    for kind, key, entry, _, what, fields in changes(con, since, until):
        total[what] += 1
        groups.setdefault((kind, key), {}).setdefault(what, []).append(
            (entry or "whole") + (f" ({', '.join(fields)})" if fields else ""))
    lines = [f"{total['added']} added, {total['changed']} changed, {total['removed']} removed"]
    for (kind, key), whats in sorted(groups.items()):
        parts = []
        for what in ("added", "changed", "removed"):
            items = list(dict.fromkeys(whats.get(what, [])))
            if items:
                parts.append(f"{what} " + ", ".join(items[:most]) + (f" and {len(items) - most} more" if len(items) > most else ""))
        lines.append(f"{kind}{' ' + key if key else ''}: " + "; ".join(parts))
    return lines
