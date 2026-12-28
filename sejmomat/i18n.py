"""Interface strings for the English edition, and dates, numbers and plurals in either language.

Templates and Python labels are written in Polish, the source language: the Polish pages show them as they
are, and `translator("en")` maps them to English through the gettext catalog locale/en/LC_MESSAGES/messages.po
(msgid: the Polish text, msgstr: its English). tools/i18n.sh brings the catalog up to date with the code
(locale/README.md). Legal text and data from the API (topics, titles, amendment text) are never translated.
"""
import hashlib
import json
import unicodedata
from datetime import datetime
from functools import lru_cache

from .config import ROOT

LOCALE = ROOT / "locale"


def N_(s):
    """Marks a string to translate later, where it is defined rather than shown (a label in a table, a
    constant): `_()` translates it on the page, and tools/i18n.sh finds it here for the catalog."""
    return s


LANGS = ("pl", "en")

# a term's place in an MP's career, as a word ("szósta kadencja"): reads more easily than "6."
ORDINALS = ["pierwsza", "druga", "trzecia", "czwarta", "piąta", "szósta", "siódma", "ósma", "dziewiąta", "dziesiąta"]

MONTHS = {
    "pl": ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca",
           "sierpnia", "września", "października", "listopada", "grudnia"],
    "en": ["January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December"],
}

@lru_cache(maxsize=None)
def _entries(lang):
    """The usable entries of a language's catalog as (msgid, text, files using it): translated, not marked
    fuzzy (the Polish text changed since; tools/i18n.sh marks them) or left empty. () without the file."""
    path = LOCALE / lang / "LC_MESSAGES" / "messages.po"
    if not path.exists():
        return ()
    from babel.messages.pofile import read_po   # only here: the stream and the quick publish need no Babel
    with open(path, "rb") as f:
        po = read_po(f)
    return tuple((m.id, m.string, frozenset(loc for loc, _ in m.locations))
                 for m in po if m.id and isinstance(m.id, str) and m.string and not m.fuzzy)


def catalog(lang):
    """{msgid: text} of a language's catalog."""
    return {k: v for k, v, _ in _entries(lang)}


def script_catalog(lang):
    """{msgid: text} of the strings browser scripts translate themselves (gettext("…") in static/*.js), for
    window.SM_T on every page of the language. {} for Polish."""
    return {k: v for k, v, files in _entries(lang) if any(f.startswith("static/") for f in files)}


@lru_cache(maxsize=None)
def script_texts(lang):
    """(address, source) of the one script that gives every page of the language script_catalog(): dane/slowa-en.js,
    its version in the address. In the pages themselves it was 23 KB in each of some 37,000 (December 2026)."""
    source = f"window.SM_T={json.dumps(script_catalog(lang), ensure_ascii=False, sort_keys=True, separators=(',', ':'))};\n"
    return f"dane/slowa-{lang}.js?v={hashlib.sha256(source.encode()).hexdigest()[:10]}", source


def translator(lang):
    """The _() of a language's pages. Polish: the text as written. Otherwise the catalog's text, or the Polish
    if it has none, remembering what was missing (t.missing; the build lists it)."""
    if lang == "pl":
        return lambda s: s
    texts = catalog(lang)
    missing = set()

    def t(s):
        if s not in texts:
            missing.add(s)
        return texts.get(s, s)

    t.missing = missing
    return t


def date_fmt(lang):
    def fmt(value, with_time=False):
        d = datetime.fromisoformat(value) if isinstance(value, str) else value
        month = MONTHS[lang][d.month - 1]
        out = f"{d.day} {month} {d.year}" if lang == "pl" else f"{month} {d.day}, {d.year}"
        return f"{out}, {d:%H:%M}" if with_time else out
    return fmt


def date_range_fmt(lang):
    """"20–22 października 2026" / "October 20–22, 2026"; a day alone as date_fmt has it."""
    one = date_fmt(lang)

    def fmt(first, last):
        a = datetime.fromisoformat(first) if isinstance(first, str) else first
        b = datetime.fromisoformat(last) if isinstance(last, str) else last
        if a.date() == b.date():
            return one(a)
        if (a.year, a.month) != (b.year, b.month):
            return f"{one(a)} – {one(b)}"
        return f"{a.day}–{one(b)}" if lang == "pl" else f"{MONTHS[lang][a.month - 1]} {a.day}–{b.day}, {a.year}"
    return fmt


def plural_fmt(lang):
    """n | plural("punkt", "punkty", "punktów"): the Polish form for n; in
    English the first form for 1, else the second (each passed through _())."""
    def fmt(n, one, few, many):
        if lang != "pl":
            return one if n == 1 else few
        if n == 1:
            return one
        return few if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else many
    return fmt


def pct_fmt(lang):
    def fmt(x):
        s = f"{x * 100:.1f}"
        return (s.replace(".", ",") if lang == "pl" else s) + "%"
    return fmt


def report(lang="en"):
    """What a catalog still lacks: (msgids with no text, msgids marked fuzzy), in catalog order."""
    from babel.messages.pofile import read_po
    with open(LOCALE / lang / "LC_MESSAGES" / "messages.po", "rb") as f:
        po = read_po(f)
    entries = [m for m in po if m.id and isinstance(m.id, str)]
    return [m.id for m in entries if not m.string], [m.id for m in entries if m.string and m.fuzzy]


if __name__ == "__main__":
    empty, fuzzy = report()
    for title, ids in (("untranslated", empty), ("fuzzy (the Polish changed: check the English, then remove the flag)", fuzzy)):
        if ids:
            print(f"{len(ids)} {title}:")
            print("\n".join(f"  {s}" for s in ids))
    if not empty and not fuzzy:
        print("English catalog complete")


# ---- Polish alphabetical order

_ALPHABET = "aąbcćdeęfghijklłmnńoópqrsśtuvwxyzźż"
_RANK = {ch: 1000 + i for i, ch in enumerate(_ALPHABET)}


def polish_key(text):
    """Sort key in Polish alphabetical order: ą after a, ł after l, ż last; case ignored. Spaces, hyphens and
    digits come before letters ("Jan Kowalski" before "Janina"), and a foreign letter sorts as its base letter
    (é as e). Python compares strings by code, which put Ł, Ś and Ż after Z."""
    out = []
    for ch in (text or "").lower():
        rank = _RANK.get(ch)
        if rank is None:
            rank = _RANK.get(unicodedata.normalize("NFD", ch)[0], ord(ch) if ord(ch) < 128 else 2000 + ord(ch))
        out.append(rank)
    return out


def polish_sort(items, attribute=None):
    """A Jinja filter: items in Polish alphabetical order, by an attribute or key if given."""
    get = (lambda x: x) if attribute is None else (lambda x: x[attribute] if isinstance(x, dict) else getattr(x, attribute))
    return sorted(items, key=lambda x: polish_key(str(get(x))))
