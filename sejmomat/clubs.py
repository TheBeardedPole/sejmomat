"""Clubs: one place for how the site names, colours and groups them.

Python imports from here. The browser gets the same tables from two files this module writes:
static/clubs.js (window.SM_CLUBS, and module.exports for Node) and the club colours block in
static/style.css (--c-<id> variables, between the "clubs.py" markers). Both are committed, since the
quick publish uploads static/ without building; after changing a table here run

    python -m sejmomat.clubs

and commit what it writes (tests/test_clubs.py fails while they are out of date).

Ids are the Sejm API's ("KO", "PSL-TD", "Konfederacja_KP", "niez." for independents, "?" for an MP whose
club is unknown); they stay ids in addresses and data, and are shown through label() or short().
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"

INDEPENDENT = "niez."
# MPs outside any club: no club line to follow or break, and no club page
NO_CLUB = frozenset({INDEPENDENT, "?"})

# The governing coalition since December 2023. Every other club is in opposition; independents are neither.
# Polska2050-TD is the club's earlier id (renamed Polska2050), kept for votes cast under it.
COALITION = ("KO", "Lewica", "Polska2050", "Centrum", "PSL-TD", "Polska2050-TD")   # in the order texts name them

# Ids that cannot be shown as they are (the API's id drops a Polish letter or has an underscore). Every
# other club is shown by its id. label() puts these right wherever they stand in a text
# ("PiS → RozwojPlus", "PiS + RozwojPlus").
LABEL = {"RozwojPlus": "Rozwój Plus", "Konfederacja_KP": "Konfederacja KP", "Polska2050": "Polska 2050",
         "Polska2050-TD": "Polska 2050-TD"}
_LABEL_RE = re.compile(r"(?<![\w-])(" + "|".join(map(re.escape, LABEL)) + r")(?![\w-])")

# Names short enough for a post or an image (Sejmdle has its own, longer list: CLUB_SHORT in
# games/sejmdle/sejmdle.js).
SHORT = {"Polska2050": "Polska 2050", "Polska2050-TD": "Polska 2050", "PSL-TD": "PSL", "RozwojPlus": "Rozwój Plus",
         "Konfederacja_KP": "Konfederacja KP", INDEPENDENT: "niezrzeszeni", "(nieustalony)": "autor nieustalony"}

# Club colours: the light theme's, then the dark theme's (brighter, for a dark background). "other" is any
# club not listed, independents included.
COLOURS = {
    "light": {"KO": "#eb6834", "PiS": "#2a78d6", "RozwojPlus": "#1baf7a", "Polska2050": "#eda100", "PSL-TD": "#008300",
              "Lewica": "#c2185b", "Konfederacja": "#4a3aa7", "Centrum": "#9e7bd8", "Razem": "#b03a8a",
              "Demokracja": "#4f8fb0", "Republikanie": "#1f4fa0", "Konfederacja_KP": "#7f6fd1", "Kukiz15": "#6e6e6e",
              "other": "#a3a3a3"},
    "dark": {"KO": "#f07a45", "PiS": "#4a90e8", "RozwojPlus": "#22c08a", "Polska2050": "#f2b01c", "PSL-TD": "#2aa52a",
             "Lewica": "#e0457f", "Konfederacja": "#8f84ee", "Centrum": "#b39af0", "Razem": "#d063aa",
             "Demokracja": "#79acc4", "Republikanie": "#5a86d8", "Konfederacja_KP": "#a99cf0", "Kukiz15": "#9a9a9a",
             "other": "#7d7d7d"},
}
# The order every list of clubs follows, the same on every page (the order of COLOURS above): a club's earlier id
# right after the club it became, clubs not listed after these, independents last. Not a ranking.
ORDER = tuple(c for c in COLOURS["light"] if c != "other")

# Ids that take another club's colour: a club's earlier id, and the provisional ids of the first sitting day
# (model.merge_opening_ids).
SAME_COLOUR = {"Polska2050-TD": "Polska2050", "PSL": "PSL-TD", "Nowa_Lewica": "Lewica"}

# Club logos: squares made by tools/logos/make.py from tools/logos/src (sources and licences in tools/logos/README.md),
# under static/logos/, listed with what each needs in static/logos/index.json: {club: {"file", "tile": [themes]}},
# "tile" naming the themes ("light", "dark") whose page the logo does not stand out from, where the site sets it on a
# tile. Ids in SAME_COLOUR use their club's logo; a club not listed has none.
# The social media workflows check out only sejmomat/ and a few data files (no static/): there no club has a logo.
_LOGOS = STATIC / "logos" / "index.json"
LOGOS = json.loads(_LOGOS.read_text(encoding="utf-8")) if _LOGOS.exists() else {}

# Clubs from left to right, for Sejmdle's "Zgadnij posła" (its hints say whether the MP sits to the left or
# right; api_out writes it to api/v1/games.json as clubAxis). An editorial judgment, not data: adjust here. Clubs
# not listed (and independents) have no position. "Demokracja" is the circle around Paweł Kukiz (Demokracja
# Bezpośrednia, earlier Kukiz'15).
AXIS = ("Razem", "Lewica", "Polska2050", "KO", "Centrum", "PSL-TD", "RozwojPlus", "PiS", "Demokracja", "Konfederacja",
        "Konfederacja_KP")


def label(text):
    """A club id, or a text with club ids in it, as readers see it: "RozwojPlus" -> "Rozwój Plus"."""
    return _LABEL_RE.sub(lambda m: LABEL[m.group(1)], text) if isinstance(text, str) else text


def short(club):
    return SHORT.get(club, club)


def slug(club):
    """A club's page name, klub/<slug>.html."""
    return re.sub(r"[^\w-]", "", club) or "klub"


def side(club):
    """"coalition", "opposition", or None for independents and an unknown club."""
    if not club or club in NO_CLUB:
        return None
    return "coalition" if club in COALITION else "opposition"


def order(club):
    """The sort key of ORDER: sorted(ids, key=order) lists clubs as every page does."""
    base = SAME_COLOUR.get(club, club)
    return (club in NO_CLUB, ORDER.index(base) if base in ORDER else len(ORDER), base != club, club)


def colour_key(club):
    """The id whose colour a club takes: its own, a club it continues, or "other"."""
    club = SAME_COLOUR.get(club, club)
    return club if club in COLOURS["light"] else "other"


def colour(club, theme="light"):
    return COLOURS[theme][colour_key(club)]


def logo(club):
    """A club's logo as a path under static/ ("logos/KO.svg"), or None."""
    info = LOGOS.get(club) or LOGOS.get(SAME_COLOUR.get(club))
    return f"logos/{info['file']}" if info else None


def logo_class(club):
    """The logo's classes: "club-logo", plus "tile-dark" / "tile-light" for a theme it needs a tile in."""
    info = LOGOS.get(club) or LOGOS.get(SAME_COLOUR.get(club)) or {}
    return " ".join(["club-logo"] + [f"tile-{t}" for t in info.get("tile", [])])


# ---- the browser's copies (static/clubs.js, the block in static/style.css)

CSS_START = "/* clubs: written by python -m sejmomat.clubs from sejmomat/clubs.py; edit it there */"
CSS_END = "/* clubs: end */"


def _vars(theme):
    own = [f"--c-{c}: {v};" for c, v in COLOURS[theme].items()]
    same = [f"--c-{c}: var(--c-{to});" for c, to in SAME_COLOUR.items()] if theme == "light" else []
    lines, line = [], "  "
    for part in own + same:
        if len(line) + len(part) > 118:
            lines.append(line.rstrip())
            line = "  "
        line += part + " "
    lines.append(line.rstrip())
    return "\n".join(lines)


def css():
    """The --c-<id> variables, light then dark (by the reader's system, unless they chose a theme). The ids
    in SAME_COLOUR point at their club's variable, so they follow it in either theme."""
    dark = _vars("dark")
    return "\n".join([
        CSS_START,
        ":root {", _vars("light"), "}",
        '@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {', dark, "} }",
        ':root[data-theme="dark"] {', dark, "}",
        CSS_END,
    ])


def js():
    data = {"INDEPENDENT": INDEPENDENT, "NO_CLUB": sorted(NO_CLUB), "COALITION": list(COALITION), "ORDER": list(ORDER),
            "LABEL": LABEL, "SHORT": SHORT, "COLOURS": COLOURS, "SAME_COLOUR": SAME_COLOUR,
            "LOGOS": LOGOS}
    body = json.dumps(data, ensure_ascii=False, indent=2)
    return f"""// Clubs: names, colours and sides, as sejmomat/clubs.py has them. Written by python -m sejmomat.clubs:
// edit sejmomat/clubs.py, not this file. window.SM_CLUBS in the browser, module.exports in Node.
(function (root) {{
  const C = {body};
  // a club id as readers see it: "RozwojPlus" -> "Rozwój Plus"
  C.label = (club) => C.LABEL[club] || club;
  C.short = (club) => C.SHORT[club] || club;
  C.isClub = (club) => !!club && !C.NO_CLUB.includes(club);
  // a club's page name, klub/<slug>.html ("niez." -> "niez")
  C.slug = (club) => club.replace(/[^\\p{{L}}\\p{{N}}_-]/gu, "") || "klub";
  // "coalition", "opposition", or null for independents and an unknown club
  C.side = (club) => !C.isClub(club) ? null : C.COALITION.includes(club) ? "coalition" : "opposition";
  // the id whose colour a club takes ("other" if none), and its CSS variable
  C.colourKey = (club) => {{ const c = C.SAME_COLOUR[club] || club; return c in C.COLOURS.light ? c : "other"; }};
  C.colourVar = (club) => `var(--c-${{C.colourKey(club)}})`;
  // the sort key of ORDER, as sejmomat/clubs.py order(): [...ids].sort((a, b) => C.compare(a, b))
  C.compare = (a, b) => {{
    const key = (c) => {{ const base = C.SAME_COLOUR[c] || c, i = C.ORDER.indexOf(base);
      return [C.NO_CLUB.includes(c) ? 1 : 0, i < 0 ? C.ORDER.length : i, base === c ? 0 : 1]; }};
    const x = key(a), y = key(b);
    return x[0] - y[0] || x[1] - y[1] || x[2] - y[2] || (a < b ? -1 : a > b ? 1 : 0);
  }};
  // a club's logo as a path under static/ ("logos/KO.svg"), or null; ids in SAME_COLOUR use their club's
  C.logo = (club) => {{ const n = C.LOGOS[club] || C.LOGOS[C.SAME_COLOUR[club]]; return n ? `logos/${{n.file}}` : null; }};
  // its classes: "club-logo", plus "tile-dark" / "tile-light" for a theme whose page it needs a tile on
  C.logoClass = (club) => {{ const n = C.LOGOS[club] || C.LOGOS[C.SAME_COLOUR[club]] || {{}};
    return ["club-logo", ...(n.tile || []).map((t) => `tile-${{t}}`)].join(" "); }};
  if (typeof module !== "undefined" && module.exports) module.exports = C;
  else root.SM_CLUBS = C;
}})(typeof window !== "undefined" ? window : globalThis);
"""


def write():
    """Write clubs.js and the colours block of style.css, in static/ and for the previous look in static/stary/;
    returns the files changed."""
    changed = []
    for folder in (STATIC, STATIC / "stary"):
        path = folder / "clubs.js"
        if not path.exists() or path.read_text(encoding="utf-8") != js():
            path.write_text(js(), encoding="utf-8")
            changed.append(path)
        path = folder / "style.css"
        text = path.read_text(encoding="utf-8")
        start, end = text.index(CSS_START), text.index(CSS_END) + len(CSS_END)
        new = text[:start] + css() + text[end:]
        if new != text:
            path.write_text(new, encoding="utf-8")
            changed.append(path)
    return changed


if __name__ == "__main__":
    for p in write():
        print(f"wrote {p.relative_to(ROOT)}")
    sys.exit(0)
