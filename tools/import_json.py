"""Moves the fetched data from data/ into a new SQLite database and checks that all of it arrived (docs/dane.md, 8).

    python tools/import_json.py cache/sejmomat.db              import, check, mark complete
    python tools/import_json.py cache/sejmomat.db --check      compare an existing database with data/, change nothing

Reads only the files, never the Sejm's API: some of what they hold is no longer published. The import goes into
<database>.partial and takes the database's name only after two checks: every kind counted in the files and in the
tables, and every file written back from the database and compared with the original. So a failed import leaves no
database behind, and can simply be run again. An existing database is never overwritten. The third check, the whole
site built from both, is `python -m sejmomat build` with and without SEJMOMAT_DB, compared with `diff -rq`.
"""
import argparse
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sejmomat import database as db   # noqa: E402
from sejmomat.config import DATA, ROOT   # noqa: E402

FOLDERS = ("votings", "speeches", "prints", "passed", "acts")


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _text(path):
    return path.read_bytes().decode("utf-8")   # as it is: read_text would turn \r\n into \n


def fetched_files(data):
    """Every file of the fetched data, by its path in data/."""
    out = {f"{n}.json": data / f"{n}.json" for n in db.DOCUMENTS if (data / f"{n}.json").exists()}
    for folder in FOLDERS:
        out.update((f"{folder}/{p.name}", p) for p in (data / folder).iterdir())
    return out


def fill(con, data):
    for name in db.DOCUMENTS:
        path = data / f"{name}.json"
        if path.exists():
            db.write_document(con, name, _load(path))
    for p in (data / "votings").glob("*.json"):
        db.write_sitting(con, _load(p))
    for p in (data / "speeches").glob("*.json"):
        db.write_speech_day(con, _load(p))
    for p in (data / "prints").glob("*.json"):
        if p.name.startswith("_") or p.name.endswith(".docx.json"):
            continue
        text, docx = p.with_suffix(".txt"), p.with_suffix(".docx.json")
        db.write_print(con, p.stem, _load(p))
        if text.exists():
            db.write_print_text(con, p.stem, _text(text))
        if docx.exists():
            db.write_print_docx(con, p.stem, _load(docx))
    if (data / "prints" / "_missing.json").exists():
        db.write_missing_prints(con, _load(data / "prints" / "_missing.json"))
    for p in (data / "passed").glob("*.json"):
        db.write_passed(con, _load(p), _text(p.with_suffix(".txt")))
    for p in (data / "acts").glob("*.txt"):
        if p.name == "_scanned.txt":
            db.set_meta(con, "acts_scanned", _text(p))
            continue
        meta = p.with_suffix(".json")
        db.write_act(con, p.stem.replace("-", "/"), _load(meta) if meta.exists() else None, _text(p))


def count_files(data):
    """Records of each kind, counted straight from the files."""
    c = Counter()
    doc = {n: _load(data / f"{n}.json") if (data / f"{n}.json").exists() else [] for n in db.DOCUMENTS}
    for name, table in (("mps", "mp"), ("committees", "committee"), ("rcl", "rcl"), ("consultations", "consultation"),
                        ("processes", "process"), ("vetoes", "veto"), ("proceedings", "proceeding")):
        c[table] = len(doc[name])
    c["committee_member"] = sum(len(x["members"]) for x in doc["committees"])
    c["past_mp"] = sum(map(len, dict(doc["past_terms"]).values()))
    c["committee_meeting"] = sum(map(len, dict(doc["committee_sittings"]).values()))
    c["process_stage"] = sum(len(p["stages"]) for p in dict(doc["processes"]).values())
    asked = [q for listed in dict(doc["questions"]).values() for q in listed]
    c["question"], c["question_author"], c["question_reply"] = len(asked), sum(len(q["from"]) for q in asked), sum(len(q["replies"]) for q in asked)
    for p in (data / "votings").glob("*.json"):
        votes = _load(p)["votings"]
        c["vote"] += len(votes)
        c["ballot"] += sum(len(mps) for v in votes for groups in v["ballots"].values() for mps in groups.values())
    for p in (data / "speeches").glob("*.json"):
        c["speech_day"] += 1
        c["speech"] += len(_load(p)["statements"])
    names = [p.name for p in (data / "prints").iterdir() if not p.name.startswith("_")]
    c["print_docx"] = sum(n.endswith(".docx.json") for n in names)
    c["print"] = sum(n.endswith(".json") for n in names) - c["print_docx"]
    c["print_text"] = sum(n.endswith(".txt") for n in names)
    missing = data / "prints" / "_missing.json"
    c["print_missing"] = len(_load(missing)) if missing.exists() else 0
    c["passed_act"] = len(list((data / "passed").glob("*.txt")))
    c["act"] = sum(not p.name.startswith("_") for p in (data / "acts").glob("*.txt"))
    return dict(c)


def count_tables(con, kinds):
    return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in kinds}


def _same_day(a, b):
    """A transcript day whose own few fields are only in another order (older files have "day" last); the speeches
    must match to the letter."""
    a, b = json.loads(a), json.loads(b)
    return a == b and db.dumps(a["statements"]) == db.dumps(b["statements"])


def check(con, data):
    """The first two checks. Returns (the counts, the problems found)."""
    problems = []
    files = count_files(data)
    tables = count_tables(con, files)
    for kind in files:
        mark = "" if files[kind] == tables[kind] else "   DIFFERENT"
        print(f"  {kind:18} {files[kind]:>9,} in files {tables[kind]:>9,} in the database{mark}")
        if mark:
            problems.append(f"{kind}: {files[kind]} in the files, {tables[kind]} in the database")
    for text, index in (("speech", "speech_search"), ("print_text", "print_search")):
        if (n := count_tables(con, [index])[index]) != tables.get(text):
            problems.append(f"{index}: {n} in the search index, {tables.get(text)} {text}")
    left = fetched_files(data)
    same = reordered = 0
    for name, text in db.export(con):
        path = left.pop(name, None)
        if path is None:
            problems.append(f"{name}: in the database, not in the files")
        elif (original := _text(path)) == text:
            same += 1
        elif name.startswith("speeches/") and _same_day(original, text):
            reordered += 1
        else:
            problems.append(f"{name}: reads back differently")
    problems += [f"{name}: not in the database" for name in left]
    print(f"  {same:,} files read back to the byte, {reordered} with the day's own fields in another order")
    broken = con.execute("PRAGMA foreign_key_check").fetchall()
    problems += [f"a broken link in {t} (row {r}) to {parent}" for t, r, parent, _ in broken[:20]]
    if (state := con.execute("PRAGMA integrity_check").fetchone()[0]) != "ok":
        problems.append(f"integrity: {state}")
    return files, problems


def report(problems):
    for p in problems[:50]:
        print("PROBLEM:", p)
    if problems:
        print(f"{len(problems)} problems")
    return 1 if problems else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("database", type=Path)
    ap.add_argument("--data", type=Path, default=DATA)
    ap.add_argument("--check", action="store_true", help="only compare an existing database with the files")
    args = ap.parse_args(argv)
    if args.check:
        return report(check(db.reader(args.database), args.data)[1])
    if args.database.exists():
        raise SystemExit(f"{args.database} exists; move it away first (nothing is overwritten)")
    args.database.parent.mkdir(parents=True, exist_ok=True)
    partial = args.database.with_name(args.database.name + ".partial")
    partial.unlink(missing_ok=True)   # left by an import that failed
    con = db.create(partial)
    con.execute("PRAGMA journal_mode = OFF")   # a throwaway file until it is checked
    con.execute("PRAGMA synchronous = OFF")
    con.execute("PRAGMA cache_size = -500000")
    print("importing")
    with db.transaction(con):
        fill(con, args.data)
    print("checking")
    counts, problems = check(con, args.data)
    if problems:
        con.close()
        report(problems)
        print(f"not complete: left as {partial} to look into")
        return 1
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    db.mark_complete(con, {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "commit": commit, "counts": counts})
    con.execute("ANALYZE")
    con.execute("PRAGMA synchronous = FULL")
    con.execute("PRAGMA journal_mode = WAL")
    con.close()
    partial.rename(args.database)
    print(f"complete: {args.database}, {args.database.stat().st_size / 1e6:,.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
