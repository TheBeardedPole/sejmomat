"""The English catalog against the code: every string the templates and modules translate has English, and the
Polish pages (the quick publish's Sejmdle header, the stream's imports) need no Babel."""
import json
import subprocess
import sys
from pathlib import Path

from babel.messages.pofile import read_po

from sejmomat import i18n

ROOT = Path(__file__).resolve().parent.parent


def extracted(tmp_path):
    pot = tmp_path / "messages.pot"
    subprocess.run([sys.executable, "-m", "babel.messages.frontend", "-q", "extract", "-F", "babel.cfg", "-k", "N_",
                    "-o", str(pot), "."], cwd=ROOT, check=True)
    with open(pot, "rb") as f:
        return {m.id for m in read_po(f) if m.id}


def test_every_string_has_english(tmp_path):
    english = i18n.catalog("en")
    missing = sorted(s for s in extracted(tmp_path) if isinstance(s, str) and s not in english)
    assert not missing, f"run tools/i18n.sh and translate: {missing}"


def test_catalog_has_nothing_pending():
    empty, fuzzy = i18n.report("en")
    assert not empty and not fuzzy, f"run python -m sejmomat.i18n: {empty + fuzzy}"


def test_polish_needs_no_babel():
    code = ("import sys; sys.modules['babel'] = None\n"
            "from sejmomat import sejmdle, social, facts\n"
            "assert sejmdle.header().startswith('<')\n")
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True)


def test_translator():
    en, pl = i18n.translator("en"), i18n.translator("pl")
    assert en("Posłowie") == "MPs" and pl("Posłowie") == "Posłowie"
    assert en("nie ma takiego tekstu") == "nie ma takiego tekstu" and en.missing == {"nie ma takiego tekstu"}


def test_polish_order():
    from sejmomat.i18n import polish_key, polish_sort
    names = ["Żukowska", "Łącki", "adam", "Łukaszewicz", "Zenon", "Lis", "Śmiszek", "Sowa", "Janina", "Jan Kowalski",
             "Nowak-Jeziorańska", "Nowak", "Éluard", "Quinn"]
    want = ["adam", "Éluard", "Jan Kowalski", "Janina", "Lis", "Łącki", "Łukaszewicz", "Nowak", "Nowak-Jeziorańska",
            "Quinn", "Sowa", "Śmiszek", "Zenon", "Żukowska"]
    assert sorted(names, key=polish_key) == want
    assert polish_sort([{"tag": "Żywność"}, {"tag": "Cło"}, {"tag": "Zdrowie"}], "tag") == [{"tag": "Cło"}, {"tag": "Zdrowie"}, {"tag": "Żywność"}]
    assert polish_key(None) == []


def test_script_texts_are_one_file_not_in_the_pages():
    """The browser scripts' English is a file the pages load, not a copy in each (23 KB a page, December 2026)."""
    from sejmomat import i18n
    from sejmomat.config import TEMPLATES
    address, source = i18n.script_texts("en")
    assert address.startswith("dane/slowa-en.js?v=")
    assert json.loads(source.removeprefix("window.SM_T=").rstrip().rstrip(";")) == i18n.script_catalog("en")
    for name in ("base.html", "stary/base.html", "sejmplayer.html"):
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        assert text.index("{{ script_texts }}") < text.index("window.gettext="), name
