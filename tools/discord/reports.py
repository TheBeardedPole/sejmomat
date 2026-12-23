"""Reports from the VPS's jobs for #bot-log (docs/dane.md, B 7): a job (backup.sh, restore-test.sh, later site.sh's daily
changes) writes a short text file into REPORTS; the bot posts each one once, oldest first, and moves it to sent/,
where a month's worth is kept. Apart from bot.py so it can be tested without Discord."""
import os
import time
from pathlib import Path

REPORTS = Path(os.environ.get("SEJMOMAT_REPORTS") or "/var/lib/sejmomat/reports")
LIMIT = 1900          # a Discord message holds 2,000 characters
KEEP_SENT = 30 * 86400


def waiting(folder=REPORTS):
    """[(path, text)] of the reports not posted yet, oldest first; a text too long for a message is cut."""
    if not folder.is_dir():
        return []
    files = sorted((p for p in folder.glob("*.txt") if p.is_file()), key=lambda p: (p.stat().st_mtime, p.name))
    out = []
    for p in files:
        text = p.read_text(encoding="utf-8", errors="replace").strip()
        out.append((p, text if len(text) <= LIMIT else text[:LIMIT] + "\n…"))
    return out


def sent(path, now=None):
    """Moves a posted report to sent/ (a name taken there gets the time), and drops those sent a month ago."""
    done = path.parent / "sent"
    done.mkdir(exist_ok=True)
    target = done / path.name
    if target.exists():
        target = done / f"{path.stem}-{int(now or time.time())}{path.suffix}"
    path.replace(target)
    for old in done.glob("*.txt"):
        if (now or time.time()) - old.stat().st_mtime > KEEP_SENT:
            old.unlink()
