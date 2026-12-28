"""Text from the Sejm's data cannot break out of a calendar line (sejmomat/feeds.py) or out of the embed code's
attributes (templates/_follow.html)."""
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from sejmomat import feeds

ROOT = Path(__file__).resolve().parent.parent


def _unfold(text):
    return text.replace("\r\n ", "")


def test_ics_text_cannot_start_a_property(tmp_path):
    out = tmp_path / "k.ics"
    feeds.ics(out, "Kalendarz", [{
        "uid": "x@sejmomat\r\nATTENDEE:mailto:a@b.c", "start": "2027-01-13",
        "summary": "Posiedzenie\r\nATTACH:http://zly.example\rX-A:1\x07",
        "description": "linia\nlinia 2", "url": "posiedzenie/73.html\r\nX-B:2"}], "https://example.pl/sejm-beta/")
    raw = out.read_bytes().decode("utf-8")
    lines = _unfold(raw).split("\r\n")
    names = [line.split(":", 1)[0].split(";", 1)[0] for line in lines if line]
    assert not {"ATTENDEE", "ATTACH", "X-A", "X-B"} & set(names)
    assert "\x07" not in raw
    assert any(line.startswith("SUMMARY:Posiedzenie\\nATTACH") for line in lines)
    assert any(line == "DESCRIPTION:linia\\nlinia 2" for line in lines)


def test_ics_lines_fold_at_75_octets(tmp_path):
    out = tmp_path / "k.ics"
    feeds.ics(out, "K", [{"uid": "u", "start": "2027-01-13", "summary": "Ustawa o zmianie ustawy " * 10}], "")
    for line in out.read_bytes().split(b"\r\n"):
        assert len(line) <= 75


def test_embed_code_escapes_quotes():
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html"]))
    env.globals["_"] = lambda s: s
    html = env.from_string('{% from "_follow.html" import embed with context %}{{ embed(u, t) }}').render(
        u='https://example.pl/sejm-beta/a.html" onload="alert(1)', t='Ustawa "o czymś" <b>')
    area = html.split("<textarea", 1)[1].split("</textarea>", 1)[0]
    # what the reader copies is the textarea's text: the quotes stay inside the attributes
    assert '&amp;#34;' in area or '&amp;quot;' in area
    assert '" onload=' not in area and '&#34; onload=' not in area
    assert "<b>" not in area
