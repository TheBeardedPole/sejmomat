"""Compares the database of the parallel run with the files GitHub's update commits (tools/vps/baza.sh).

    python tools/vps/compare_db.py <database> --seen <seen.json>

The two are fetched at different times, so some difference is expected: a vote or a transcript published in between. So
each is listed, and one still there at the next run with the same file beside it is marked to look into (--seen keeps
what was there last time). Changes neither the database nor the files.
"""
import argparse
import hashlib
import json
from pathlib import Path

from sejmomat import database as db
from sejmomat.config import DATA
from tools.import_json import _same_day, _text, fetched_files


def what_differs(name, file, base):
    """A few words on how two versions of a file differ."""
    if not name.endswith(".json"):
        return f"{len(file):,} characters in the file, {len(base):,} in the database"
    file, base = json.loads(file), json.loads(base)
    if type(file) is not type(base):
        return "another kind of value"
    if isinstance(file, dict):
        keys = [k for k in dict.fromkeys([*file, *base]) if file.get(k) != base.get(k) or (k in file) != (k in base)]
        if len(keys) == 1 and isinstance(file.get(keys[0]), list) and isinstance(base.get(keys[0]), list):
            return f"{keys[0]}: " + what_differs(name, json.dumps(file[keys[0]]), json.dumps(base[keys[0]]))
        return (f"{len(keys)} of {len(file)} entries: {', '.join(keys[:5])}" + ("…" if len(keys) > 5 else "")) if keys else "only the order"
    if isinstance(file, list):
        row = lambda x: json.dumps(x, sort_keys=True)
        a, b = {row(x) for x in file}, {row(x) for x in base}
        return f"{len(file)} in the file, {len(base)} in the database; {len(a - b)} only in the file, {len(b - a)} only in the database" if a != b else "only the order"
    return "another value"


def compare(con, data):
    """{file: (where, how it differs, the file's hash)}, and how many are the same."""
    left, out, same = fetched_files(data), {}, 0
    for name, text in db.export(con):
        path = left.pop(name, None)
        if path is None:
            out[name] = ("only in the database", "", "")
            continue
        file = _text(path)
        if file == text or (name.startswith("speeches/") and _same_day(file, text)):
            same += 1
        else:
            out[name] = ("different", what_differs(name, file, text), hashlib.sha256(file.encode()).hexdigest())
    for name, path in left.items():
        out[name] = ("only in the files", "", hashlib.sha256(path.read_bytes()).hexdigest())
    return out, same


def report(out, same, seen):
    """The lines to show; `seen`: {file: hash} of the last run's differences."""
    stays = [n for n, (_, _, file) in out.items() if seen.get(n) == file]
    lines = [f"{same:,} files the same, {len(out)} differ, {len(stays)} of them since the last run"]
    for name in sorted(out, key=lambda n: (n not in stays, out[n][0], n)):
        where, how, _ = out[name]
        lines.append(f"{'LOOK INTO  ' if name in stays else 'new        '}{name}: {where}{': ' + how if how else ''}")
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("database", type=Path)
    ap.add_argument("--data", type=Path, default=DATA)
    ap.add_argument("--seen", type=Path, required=True)
    args = ap.parse_args()
    out, same = compare(db.reader(args.database), args.data)
    print("\n".join(report(out, same, json.loads(args.seen.read_text()) if args.seen.exists() else {})))
    args.seen.write_text(json.dumps({n: file for n, (_, _, file) in out.items()}, ensure_ascii=False, indent=0))


if __name__ == "__main__":
    main()
