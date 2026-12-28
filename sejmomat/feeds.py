"""RSS 2.0 feeds and iCalendar (.ics) files the build writes beside the pages: static files, nothing kept on a
server, so a reader can follow a bill, a committee or an MP's questions in a feed reader or a calendar.

Feeds go under `kanal/` (`kanal/ustawa/3085.xml`), calendars under `kalendarz/` (`kalendarz/komisja/ZDR.ics`); the
page links them with `templates/_follow.html` (the "Obserwuj" button) and a <link rel="alternate"> in its head.
Polish only: the English pages link the same files.

Items: {"title", "link" (absolute or relative to SITE_URL), "date" (ISO day or datetime), "description" (plain
text), "guid" (optional, the link when missing)}. Events: {"uid", "start", "end" (ISO datetimes, Warsaw time, or
ISO days for all-day events), "summary", "description", "url", "location"}.
"""
import re
from datetime import date, datetime, time, timedelta, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape

try:
    from zoneinfo import ZoneInfo
    WARSAW = ZoneInfo("Europe/Warsaw")
except Exception:   # no time zone database: Warsaw's winter time, an hour out in summer
    WARSAW = timezone(timedelta(hours=1))

FEED_ITEMS = 50   # newest items kept in a feed


def _when(value):
    """A datetime in Warsaw time from an ISO day or datetime (a day at noon, so no reader moves it a day)."""
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        dt = datetime.combine(value, time(12))
    else:
        s = str(value or "")[:19]
        dt = datetime.fromisoformat(s) if len(s) > 10 else datetime.combine(date.fromisoformat(s[:10]), time(12))
    return dt if dt.tzinfo else dt.replace(tzinfo=WARSAW)


def _absolute(link, site_url):
    if not link or link.startswith(("http://", "https://")):
        return link or site_url
    return (site_url or "").rstrip("/") + "/" + link.lstrip("/")


def rss(path, title, link, description, items, site_url, self_path):
    """Write an RSS 2.0 feed to `path`: its newest FEED_ITEMS items, newest first. `link` is the page it follows
    and `self_path` the feed's own address, both relative to `site_url`."""
    items = sorted(items, key=lambda i: _when(i["date"]), reverse=True)[:FEED_ITEMS]
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>',
           f"<title>{escape(title)}</title>", f"<link>{escape(_absolute(link, site_url))}</link>",
           f"<description>{escape(description)}</description>", "<language>pl</language>",
           f'<atom:link href="{escape(_absolute(self_path, site_url))}" rel="self" type="application/rss+xml"/>']
    if items:
        out.append(f"<lastBuildDate>{format_datetime(_when(items[0]['date']))}</lastBuildDate>")
    for i in items:
        url = _absolute(i.get("link"), site_url)
        guid = i.get("guid") or url
        out.append("<item>"
                   f"<title>{escape(i['title'])}</title><link>{escape(url)}</link>"
                   f'<guid isPermaLink="{"true" if guid == url else "false"}">{escape(guid)}</guid>'
                   f"<pubDate>{format_datetime(_when(i['date']))}</pubDate>"
                   + (f"<description>{escape(i['description'])}</description>" if i.get("description") else "")
                   + "</item>")
    out.append("</channel></rss>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


# control characters other than the line break: never written into a calendar line
_CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")


def _ics_text(s):
    """A TEXT value (RFC 5545 3.3.11): line breaks of any kind as "\\n", other control characters dropped, so no
    text from the data can end the line and start a property of its own."""
    s = _CONTROL.sub("", (s or "").replace("\r\n", "\n").replace("\r", "\n"))
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _ics_raw(s):
    """A value written as it is (UID, URL): every control character, line breaks included, dropped."""
    return re.sub(r"[\x00-\x1f\x7f]", "", str(s or ""))


def _fold(line):
    """Lines of at most 75 octets, continued with a space (RFC 5545 3.1)."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    parts, cur = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > (75 if not parts else 74):
            parts.append(cur.decode("utf-8"))
            cur = b""
        cur += b
    parts.append(cur.decode("utf-8"))
    return "\r\n ".join(parts)


def _utc(value):
    return _when(value).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def ics(path, name, events, site_url, stamp=None):
    """Write an iCalendar file of `events` to `path` (times in UTC; a day alone is an all-day event)."""
    stamp = _utc(stamp or datetime.now(timezone.utc))
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Sejmomat//sejmomat.pl//PL", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", f"X-WR-CALNAME:{_ics_text(name)}", "X-WR-TIMEZONE:Europe/Warsaw"]
    for e in events:
        lines += ["BEGIN:VEVENT", f"UID:{_ics_raw(e['uid'])}", f"DTSTAMP:{stamp}"]
        start, end = str(e["start"]), str(e.get("end") or "")
        if len(start) <= 10:
            d = date.fromisoformat(start[:10])
            lines += [f"DTSTART;VALUE=DATE:{d:%Y%m%d}", f"DTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}"]
        else:
            lines.append(f"DTSTART:{_utc(start)}")
            lines.append(f"DTEND:{_utc(end if len(end) > 10 else _when(start) + timedelta(hours=1))}")
        lines.append(f"SUMMARY:{_ics_text(e['summary'])}")
        if e.get("description"):
            lines.append(f"DESCRIPTION:{_ics_text(e['description'])}")
        if e.get("location"):
            lines.append(f"LOCATION:{_ics_text(e['location'])}")
        if e.get("url"):
            lines.append(f"URL:{_ics_raw(_absolute(e['url'], site_url))}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(("\r\n".join(_fold(line) for line in lines) + "\r\n").encode("utf-8"))
