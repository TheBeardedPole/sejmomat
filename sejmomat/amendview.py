"""What an amendment's viewer needs beyond the comparison itself (December 2026 series sejmomat-poprawka-ux).

The comparison (sejmomat/acts.compare) gives rows with <del>/<ins> words; the viewer's other views (static/amend.js:
in the text, side by side, after the amendment, list of changes, phrases instead of words) are drawn in the browser
from the same rows, which the server sends once, compactly (change_data).

Everything shown as a figure (words taken out and put in, the kind and size of a change, where in the act it is) is
counted from those rows, nothing estimated.
"""
import html
import json
import re

from . import diffscope

_TAG = re.compile(r"<[^>]+>")
_WORD = re.compile(r"\w+")

SCOPE_ORDER = {"small": 0, "medium": 1, "large": 2}


def _text(s):
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub("", s))).strip()


def command(instr):
    """The instruction of a change without the wording it quotes: 'w art. 5 pkt 1 nadać brzmienie:'."""
    head = re.split(r"\s*[„\"]", instr, maxsplit=1)[0].strip()
    return head if len(head) <= 160 else head[:157].rsplit(" ", 1)[0] + " …"


def change_data(change):
    """The change as the browser draws it, compact JSON text: {"w": where, "a": article, "r": [[depth, state, the
    row's html as the comparison made it]], "u": one-liners above, "d": below}. The browser reads the words taken out
    and put in from the html's <del> and <ins>, so its views never differ from ours."""
    return json.dumps({"w": change["where"], "a": change.get("art") or "",
                       "r": [[r["depth"], r["state"], r["html"]] for r in change["rows"]],
                       "u": change.get("up") or [], "d": change.get("down") or []},
                      ensure_ascii=False, separators=(",", ":"))


def counts(change):
    """(words taken out, words put in, rows added whole, rows removed whole) in one change."""
    out = put = added = removed = 0
    for r in change["rows"]:
        st = r["state"]
        if st == "changed":
            out += sum(len(_WORD.findall(_text(m))) for m in re.findall(r"<del>(.*?)</del>", r["html"], re.S))
            put += sum(len(_WORD.findall(_text(m))) for m in re.findall(r"<ins>(.*?)</ins>", r["html"], re.S))
        elif st == "added":
            put += len(_WORD.findall(_text(r["html"])))
            added += 1
        elif st == "removed":
            out += len(_WORD.findall(_text(r["html"])))
            removed += 1
    return out, put, added, removed


def summary(changes):
    """{"out", "put", "kinds", "scope", "count"} for the changes of an amendment: the words taken out and put in, the
    kinds of change in it (zamiana słów / nowy przepis / skreślenie, in this order), the biggest size
    (small, medium, large by sejmomat/diffscope) and how many changes it has."""
    out = put = 0
    kinds, scope = set(), "small"
    for c in changes:
        o, p, added, removed = counts(c)
        out, put = out + o, put + p
        if added:
            kinds.add("add")
        if removed:
            kinds.add("repeal")
        if any(r["state"] == "changed" for r in c["rows"]):
            kinds.add("words")
        s = diffscope.scope(c["rows"])
        if SCOPE_ORDER[s] > SCOPE_ORDER[scope]:
            scope = s
    order = [k for k in ("words", "add", "repeal") if k in kinds]
    return {"out": out, "put": put, "kinds": order, "scope": scope, "count": len(changes)}


def position(articles, changes):
    """{"total", "pins": [index of each article the changes touch, 1-based], "art": the first one's label} for the strip
    that says where in the act an amendment lands, or None when no change is placed in an article."""
    labels = list(articles)
    pins = sorted({labels.index(c["art"]) + 1 for c in changes if c.get("art") in articles})
    if not pins:
        return None
    return {"total": len(labels), "pins": pins, "art": labels[pins[0] - 1]}


NEAR = 3   # articles each side of the first touched one in the panel before the whole act is loaded


def outline(articles, pos):
    """[[label, one-liner, active]] of the articles near the first touched one (the "Ustawa wokół" panel)."""
    if not pos:
        return []
    labels = list(articles)
    i = pos["pins"][0] - 1
    lo, hi = max(0, i - NEAR), min(len(labels), i + NEAR + 1)
    return [[labels[k], re.sub(r"\s+", " ", articles[labels[k]].summary(110)), int(k + 1 in pos["pins"])] for k in range(lo, hi)]


def act_file(articles):
    """The whole act for the panel, loaded when it is opened: [[label, one-liner, [[depth, line], …]], …]."""
    return [[label, re.sub(r"\s+", " ", u.summary(110)), [[d, re.sub(r"\s+", " ", t)] for d, t in u.lines()]]
            for label, u in articles.items()]


def slug(base):
    """A file name for a base print ("u3:2100" is the act as passed)."""
    return base.replace(":", "-")
