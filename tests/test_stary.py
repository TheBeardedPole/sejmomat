"""The previous look, kept under stary/ (sejmomat/stary.py): its files, its addresses and the switch between the two."""
import re

from sejmomat import stary
from sejmomat.config import STATIC, TEMPLATES


def _templates():
    return {p.name: p.read_text(encoding="utf-8") for p in stary.OLD_TEMPLATES.glob("*.html")}


def test_its_pages_load_its_own_scripts_and_styles():
    own = {p.name for p in (STATIC / "stary").iterdir()}
    for name, text in _templates().items():
        for folder, file in re.findall(r"site_root \}\}static/((?:[\w-]+/)*)([\w.-]+\.(?:js|css))", text):
            assert (STATIC / folder / file).exists(), f"{name}: static/{folder}{file}"
            assert folder == "stary/" or file not in own, f"{name} loads the new look's {file}"
        for file in re.findall(r"static_version\(['\"]([^'\"]+)", text):
            assert file.startswith("stary/"), f"{name}: the version of {file}"


def test_it_stays_out_of_the_sites_search_and_search_engines():
    texts = _templates()
    assert not [n for n, t in texts.items() if "data-pagefind-body" in t]
    assert '<meta name="robots" content="noindex">' in texts["base.html"]


def test_both_looks_offer_the_switch_and_apply_the_choice():
    for folder, other in ((TEMPLATES, "old_look"), (stary.OLD_TEMPLATES, "new_look")):
        header, base = ((folder / n).read_text(encoding="utf-8") for n in ("_header.html", "base.html"))
        assert f'data-other="{{{{ {other} }}}}"' in header and 'data-version-pick="stary"' in header
        assert f'location.replace({{{{ {other} | tojson }}}}+location.search+location.hash)' in base
    for script in (STATIC / "header.js", STATIC / "stary" / "header.js"):
        assert 'const VERSION_KEY = "sejmomat-wyglad"' in script.read_text(encoding="utf-8")


def test_pages_are_those_it_had():
    pages = [("stats.html", "statystyki.html", {}), ("sejmplayer.html", "sejmplayer/1.html", {}),
             ("districts.html", "okregi.html", {"map_layers": [{"key": "lista"}, {"key": "klub"}], "dx": 1})]
    got = stary.pages(pages)
    assert [p for _, p, _ in got] == ["statystyki.html", "okregi.html"]
    assert [m["key"] for m in got[1][2]["map_layers"]] == ["lista"]
