"""Writes the database back as the files of data/ (docs/dane.md, 8): to compare with them, or to go back to them.

    python tools/export_json.py cache/sejmomat.db out/
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sejmomat import database as db   # noqa: E402


def main(database, out):
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty")
    n = 0
    for name, text in db.export(db.reader(database)):
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        n += 1
    print(f"{n} files written to {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
