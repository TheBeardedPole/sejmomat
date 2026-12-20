"""The part of the term a fetch covers (docs/dane.md, part B 2): `python -m sejmomat fetch --sittings 68-71`, or
`--since 2026-11-01 --until 2026-11-30`. Without one the fetch looks at the whole term, as the site's updates do.

What belongs to a period: its sittings with their votes, agendas and transcripts, the prints voted on there and their
bills, and the committee meetings, questions and vetoes dated in it.
"""
import re
from datetime import date

OPEN = "9999-12-31"   # no last day


class Period:
    """`sittings`: their numbers; `spans`: [(first day, last day), ...], ISO dates."""

    def __init__(self, sittings, spans):
        self.sittings, self.spans = frozenset(sittings), list(spans)

    def holds(self, day):
        """Whether a date (or a time, "2026-12-18T10:00:00") falls in it; None never does."""
        return bool(day) and any(a <= day[:10] <= b for a, b in self.spans)

    @property
    def start(self):
        return min(a for a, _ in self.spans)

    def __str__(self):
        days = ", ".join(f"{a} to {b}" if b != OPEN else f"from {a}" for a, b in self.spans)
        return f"{days} ({len(self.sittings)} sittings)"


def _dates(calendar):
    """{sitting: its days}, of those the Sejm has numbered."""
    return {p["number"]: sorted(p["dates"]) for p in calendar if p.get("number") and p.get("dates")}


def of_days(calendar, since=None, until=None):
    """From one day to another, both included; either may be left out."""
    span = (since or "0000-01-01", until or OPEN)
    if span[0] > span[1]:
        raise ValueError(f"the period ends ({span[1]}) before it starts ({span[0]})")
    return Period((n for n, days in _dates(calendar).items() if any(span[0] <= d <= span[1] for d in days)), [span])


def of_sittings(calendar, text):
    """"68-71,73": each run of sittings with the days from its first to its last."""
    dates, sittings, spans = _dates(calendar), set(), []
    for part in text.replace(" ", "").split(","):
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not m:
            raise ValueError(f"not a sitting or a range of them: {part!r}")
        first, last = int(m[1]), int(m[2] or m[1])
        if first > last:
            raise ValueError(f"the range {part} runs backwards")
        unknown = [n for n in (first, last) if n not in dates]
        if unknown:
            raise ValueError(f"no sitting {unknown[0]} in the Sejm's calendar")
        run = [n for n in range(first, last + 1) if n in dates]
        sittings.update(run)
        spans.append((min(dates[n][0] for n in run), max(dates[n][-1] for n in run)))
    return Period(sittings, spans)


def latest(calendar, today, count):
    """From the start of the last `count` sittings begun by `today`, on: what a new database starts with."""
    begun = sorted((days[0], n) for n, days in _dates(calendar).items() if days[0] <= today)
    if not begun:
        raise ValueError("no sitting has begun yet")
    return of_days(calendar, begun[-count:][0][0])


def day(text):
    """A command line date, checked."""
    return date.fromisoformat(text).isoformat()
