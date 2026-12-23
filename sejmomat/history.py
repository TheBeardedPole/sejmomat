"""What the fetch changed (docs/dane.md, B 7): the database keeps every entry a fetch changed or removed as it was
(table `history`, database.keep_history), so a record as of any moment can be read and a day's changes reported.

    SEJMOMAT_DB=… python -m sejmomat zmiany [--od 2026-12-20T05:00] [--do …]     # default: the last 24 hours
"""
import argparse
from datetime import datetime, timedelta, timezone

from . import store


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m sejmomat zmiany", description=__doc__.split("\n\n")[0])
    ap.add_argument("--od", help="from (UTC, ISO: 2026-12-20 or 2026-12-20T05:00); default 24 hours ago")
    ap.add_argument("--do", help="until (UTC, ISO); default now")
    a = ap.parse_args(argv)
    now = datetime.now(timezone.utc)
    since = a.od or (now - timedelta(days=1)).isoformat(timespec="seconds")
    until = a.do or "9999"
    for line in store.changes(since, until):
        print(line)
