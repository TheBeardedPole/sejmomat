"""How much an amendment changes, and how to show it (December 2026 series sejmomat-ustawa-ux, "Co zmienia poprawka":
"różne opcje z tych trzech zależnie od zakresu zmiany").

A change compared with the bill (sejmomat/acts.compare: rows "same", "changed" with <del>/<ins> words, "added",
"removed", and grey "context", "parent", "gap") is
- small: at most SMALL_WORDS words changed, in at most SMALL_SPANS places, all inside reworded rows: only the
  changed words with a few words around them, the whole provision folded;
- large: at least LARGE_WORDS words changed, or LARGE_ROWS rows or more added or removed whole, text both taken
  out and put in: the provision before and after side by side;
- medium: everything between: the provision with the changes marked in it.
The thresholds are on the method page (templates/method.html, #roznica-poprawek).
"""
import re

SMALL_WORDS, SMALL_SPANS = 12, 2
LARGE_WORDS, LARGE_ROWS = 40, 3
AROUND = 6   # words kept on each side of a small change

_MARK = re.compile(r"<(del|ins)>(.*?)</\1>", re.S)
_TAG = re.compile(r"<[^>]+>")


def _words(html):
    return len(_TAG.sub(" ", html).split())


def measure(rows):
    """(words changed, places changed, rows added or removed whole)."""
    words = spans = whole = 0
    for r in rows:
        if r["state"] == "changed":
            marks = _MARK.findall(r["html"])
            words += sum(_words(text) for _, text in marks)
            # a <del> right before an <ins> is one place
            spans += len(re.findall(r"<del>.*?</del>\s*(?:<ins>.*?</ins>)?|<ins>.*?</ins>", r["html"], re.S))
        elif r["state"] in ("added", "removed"):
            whole += 1
            words += _words(r["html"])
            spans += 1
    return words, spans, whole


def _both_ways(rows):
    """Whether a change both takes text out and puts text in (else there is nothing to set side by side)."""
    out = any(r["state"] == "removed" or (r["state"] == "changed" and "<del>" in r["html"]) for r in rows)
    put = any(r["state"] == "added" or (r["state"] == "changed" and "<ins>" in r["html"]) for r in rows)
    return out and put


def scope(rows):
    """ "small", "medium" or "large" for a change's rows; a large change that only adds or only removes text is
    shown as medium (one side would be empty)."""
    words, spans, whole = measure(rows)
    if words >= LARGE_WORDS or whole >= LARGE_ROWS:
        return "large" if _both_ways(rows) else "medium"
    if not whole and words <= SMALL_WORDS and spans <= SMALL_SPANS:
        return "small"
    return "medium"


def snippet(rows):
    """The changed words of a small change with AROUND words on each side: HTML, "…" where text is left out."""
    out = []
    for r in rows:
        if r["state"] != "changed":
            continue
        # split the row into plain words and marked pieces, keep what is near a mark
        parts = []
        pos = 0
        for m in _MARK.finditer(r["html"]):
            parts += [("w", w) for w in r["html"][pos:m.start()].split()]
            parts.append(("m", m.group(0)))
            pos = m.end()
        parts += [("w", w) for w in r["html"][pos:].split()]
        marks = [i for i, (k, _) in enumerate(parts) if k == "m"]
        if not marks:
            continue
        keep = {j for i in marks for j in range(i - AROUND, i + AROUND + 1)}
        line, gap = [], False
        for j, (k, text) in enumerate(parts):
            if j in keep:
                if gap and line:
                    line.append("…")
                line.append(text)
                gap = False
            else:
                gap = True
        if min(keep) > 0:
            line.insert(0, "…")
        if gap:
            line.append("…")
        out.append(" ".join(line))
    return " <span class=\"df-sep\">·</span> ".join(out)


def sides(rows):
    """(before, after) of a large change: the rows as they read in the bill and with the amendment, as HTML
    lines with their depth; context rows in both, grey."""
    before, after = [], []
    for r in rows:
        st, html, d = r["state"], r["html"], r["depth"]
        if st in ("context", "parent", "gap", "same"):
            before.append((d, "ctx" if st != "same" else "", html))
            after.append((d, "ctx" if st != "same" else "", html))
        elif st == "changed":
            before.append((d, "changed", _MARK.sub(lambda m: f"<del>{m.group(2)}</del>" if m.group(1) == "del" else "", html)))
            after.append((d, "changed", _MARK.sub(lambda m: f"<ins>{m.group(2)}</ins>" if m.group(1) == "ins" else "", html)))
        elif st == "removed":
            before.append((d, "removed", f"<del>{html}</del>"))
        elif st == "added":
            after.append((d, "added", f"<ins>{html}</ins>"))

    def render(lines):
        return "".join(f'<div class="r{(" r-" + c) if c else ""}" style="--d:{d}">{h}</div>' for d, c, h in lines)
    return render(before), render(after)


def view(change):
    """What templates need to show one change: {"scope", "snippet", "before", "after", "words"}."""
    rows = change.get("rows") or []
    s = scope(rows)
    words = measure(rows)[0]
    out = {"scope": s, "words": words, "snippet": "", "before": "", "after": ""}
    if s == "small":
        out["snippet"] = snippet(rows)
    elif s == "large":
        out["before"], out["after"] = sides(rows)
    return out
