"""tools/check_site.py on a small made-up site: what it reports and what it leaves alone."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_site", ROOT / "tools" / "check_site.py")
check_site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_site)


def write(site, path, text=""):
    f = site / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


def test_reports_what_is_missing_and_nothing_else(tmp_path):
    site = tmp_path / "site"
    write(site, "static/logos/KO.svg", "<svg/>")
    write(site, "klub/KO.html")
    write(site, "index.html", '<a href="klub/KO.html#x">KO</a> <img src="static/logos/KO.svg?v=1" alt="">')
    # the logo bug of December 2026: an English page looking for en/static/
    write(site, "en/klub/KO.html",
          '<img src="../../en/static/logos/KO.svg" alt=""> <a href="../../klub/KO.html">PL</a>'
          # left alone: other sites, anchors, a folder with index.html, the search index, a script's text,
          # an image with a fallback
          '<a href="https://sejm.gov.pl/x">x</a> <a href="#top">top</a> <a href="../../">home</a>'
          '<link href="../../pagefind/pagefind-ui.css"> <script>s.src = "\'+m.dataset.js+\'";</script>'
          '<img src="../../static/foto/1.jpg" onerror="this.src=\'https://api\'" alt="">'
          '<a href="../temat/nic.html">missing topic</a>')
    pages, missing = check_site.check(site)
    assert len(pages) == 3
    assert set(missing) == {"en/static/logos/KO.svg", "en/temat/nic.html"}
    assert missing["en/static/logos/KO.svg"] == {"en/klub/KO.html"}
