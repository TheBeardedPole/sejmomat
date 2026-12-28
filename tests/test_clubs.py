"""sejmomat/clubs.py and the browser's copies it writes (static/clubs.js, the colours block in static/style.css)."""
import json
import shutil
import subprocess

import pytest

from sejmomat import clubs


@pytest.mark.parametrize("folder", ["", "stary"])   # the site's own, and the previous look's (sejmomat/stary.py)
def test_browser_copies_up_to_date(folder):
    static = clubs.STATIC / folder
    assert (static / "clubs.js").read_text(encoding="utf-8") == clubs.js(), \
        f"{static}/clubs.js is out of date: run python -m sejmomat.clubs"
    assert clubs.css() in (static / "style.css").read_text(encoding="utf-8"), \
        f"the club colours in {static}/style.css are out of date: run python -m sejmomat.clubs"


def test_every_colour_in_both_themes():
    assert clubs.COLOURS["light"].keys() == clubs.COLOURS["dark"].keys()
    assert all(to in clubs.COLOURS["light"] for to in clubs.SAME_COLOUR.values())


def test_axis():
    # Sejmdle's left-to-right order: each club once, every one a club the site knows (it has a colour)
    assert len(set(clubs.AXIS)) == len(clubs.AXIS)
    assert all(c in clubs.COLOURS["light"] for c in clubs.AXIS)
    # the coalition's clubs all have a place (not the earlier ids, which take a lasting club's colour)
    assert all(c in clubs.AXIS for c in clubs.COALITION if c not in clubs.SAME_COLOUR)


def test_helpers():
    assert clubs.label("PiS → RozwojPlus") == "PiS → Rozwój Plus"
    assert clubs.label("Polska2050-TD") == "Polska 2050-TD"
    assert clubs.short("PSL-TD") == "PSL" and clubs.short("KO") == "KO"
    assert clubs.slug("niez.") == "niez" and clubs.slug("PSL-TD") == "PSL-TD"
    assert clubs.side("KO") == "coalition" and clubs.side("PiS") == "opposition"
    assert clubs.side("niez.") is None and clubs.side("?") is None
    assert clubs.colour_key("Polska2050-TD") == "Polska2050" and clubs.colour_key("niez.") == "other"


# every club id the site knows, and two odd ones: a page name must come out the same in Python and the browser
IDS = sorted({*clubs.COLOURS["light"], *clubs.SAME_COLOUR, *clubs.LABEL, *clubs.AXIS, *clubs.NO_CLUB} - {"other"}) + ["Łódź+2", ""]


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_js_agrees():
    script = """
const C = require("./static/clubs.js");
console.log(JSON.stringify({label: C.label("RozwojPlus"), side: ["KO", "PiS", "niez.", "?"].map(C.side),
  key: ["Polska2050-TD", "PSL", "niez.", "Razem"].map(C.colourKey), v: C.colourVar("Nowa_Lewica"),
  slug: IDS.map(C.slug)}));
""".replace("IDS", json.dumps(IDS))
    out = json.loads(subprocess.run(["node", "-e", script], cwd=clubs.ROOT, capture_output=True, text=True,
                                    check=True).stdout)
    assert out == {"label": "Rozwój Plus", "side": ["coalition", "opposition", None, None],
                   "key": ["Polska2050", "PSL-TD", "other", "Razem"], "v": "var(--c-Lewica)",
                   "slug": [clubs.slug(c) for c in IDS]}


def test_logos():
    # every logo named is in static/logos, made from a source in tools/logos/src; an earlier id uses its club's
    for club, info in clubs.LOGOS.items():
        assert (clubs.STATIC / "logos" / info["file"]).exists(), f"{info['file']}: run python tools/logos/make.py"
        assert set(info.get("tile", [])) <= {"light", "dark"}
        assert any((clubs.ROOT / "tools" / "logos" / "src").glob(f"{club}.*")), club
    assert clubs.logo("KO") == "logos/KO.svg"
    assert clubs.logo("Polska2050-TD") == clubs.logo("Polska2050")
    assert clubs.logo("niez.") is None and clubs.logo("?") is None


def test_style_sheets_close_every_block():
    """An @media left open swallows every rule after it (24 December 2026: the committee page lost its look on wide screens)."""
    import re
    from pathlib import Path
    for path in (Path(__file__).parent.parent / "static").glob("*.css"):
        text = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
        assert text.count("{") == text.count("}"), path.name
