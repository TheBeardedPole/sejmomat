"""Checks the built site (site/, after `python -m sejmomat build`): every page's links and files point at
something the build wrote.

    python tools/check_site.py [site]

Reads each page's href and src (and the srcset of images) and resolves those inside the site: relative addresses
from the page's folder, ones starting with "/" from the site's root. Addresses to other sites, anchors on the same
page, mailto: and data: are left alone; so is the query and the anchor of an address. A folder's address must hold
index.html. Exits 1 and lists what is missing, grouped by the address as written in the pages, with a page or two
for each. (Caught by this: club logos on English pages pointing at en/static/, December 2026.)

Run by .github/workflows/tests.yml on every pull request after a build.
"""
import os
import re
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from urllib.parse import unquote, urlsplit

TAG = re.compile(r"<[a-zA-Z][^\s/>]*(?:\s[^>]*)?>")
ATTR = re.compile(r"""\s([\w:-]+)\s*=\s*("[^"]*"|'[^']*')""")
SKIP_SCHEMES = ("http:", "https:", "mailto:", "tel:", "data:", "javascript:", "blob:")
# Addresses the build does not write: pagefind/ is the search index, made by update.yml's next step.
ALLOWED = (re.compile(r"(^|/)pagefind/"),)
# An inline script's or style's text is not markup: what looks like an attribute there is not one.
PARALLEL_FROM = 1000   # pages: below this, one process (starting more costs more than it saves)
SCRIPT_TEXT = re.compile(r"(<(script|style)\b[^>]*>).*?(</\2>)", re.I | re.S)


def addresses(html):
    """Every href, src and srcset in a page's tags; an image with an onerror fallback (an MP's photo: the site's
    copy, else the Sejm API's) is left out."""
    found = []
    for tag in TAG.finditer(SCRIPT_TEXT.sub(r"\1\3", html)):
        attrs = {k.lower(): v[1:-1] for k, v in ATTR.findall(tag.group(0))}
        if "onerror" in attrs:
            continue
        found += [attrs[k] for k in ("href", "src") if k in attrs]
        if "srcset" in attrs:
            found += [part.strip().split()[0] for part in attrs["srcset"].split(",") if part.strip()]
    return found


def target(site, page, address):
    """The file an address on a page points at, or None for one not to check."""
    address = address.strip().replace("&amp;", "&")
    if not address or address.startswith(("#", "//", "{")) or "{{" in address or "${" in address:
        return None
    if address.lower().startswith(SKIP_SCHEMES) or re.match(r"^[a-z][a-z0-9+.-]*:", address, re.I):
        return None
    path = unquote(urlsplit(address).path)
    if not path:
        return None   # only a query
    if any(p.search(path) for p in ALLOWED):
        return None
    base = site if path.startswith("/") else page.parent
    t = (base / path.lstrip("/")).resolve()
    if path.endswith("/") or t.is_dir():
        t = t / "index.html"
    return t


def check(site, workers=None):
    """The pages, and what is missing: {address: pages}. A large site is read in several processes (`workers`,
    default: one per core), each a share of the pages; the result is the same."""
    site = site.resolve()
    pages = sorted(site.rglob("*.html"))
    workers = workers or os.cpu_count() or 1
    if workers == 1 or len(pages) < PARALLEL_FROM:
        return pages, _missing(site, pages)
    missing = defaultdict(set)
    with ProcessPoolExecutor(workers) as pool:
        for part in pool.map(_missing, [site] * workers, [pages[i::workers] for i in range(workers)]):
            for address, on in part.items():
                missing[address] |= on
    return pages, missing


def _missing(site, pages):
    missing = defaultdict(set)
    exists = {}
    for page in pages:
        html = page.read_text(encoding="utf-8", errors="replace")
        for address in addresses(html):
            t = target(site, page, address)
            if t is None:
                continue
            if t not in exists:
                exists[t] = t.is_file() and (site in t.parents)
            if not exists[t]:
                missing[address if address.startswith("/") else str(t.relative_to(site) if site in t.parents else t)].add(
                    str(page.relative_to(site)))
    return missing


def main():
    site = Path(sys.argv[1] if len(sys.argv) > 1 else "site")
    if not (site / "index.html").is_file():
        sys.exit(f"{site}: no built site here (python -m sejmomat build)")
    pages, missing = check(site)
    if not missing:
        print(f"{len(pages)} pages: every link and file is there")
        return
    print(f"{len(pages)} pages: {len(missing)} addresses point at nothing", file=sys.stderr)
    shown = sorted(missing.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    for address, on in shown[:200]:
        some = ", ".join(sorted(on)[:2])
        print(f"  {address}  ({len(on)} pages, e.g. {some})", file=sys.stderr)
    if len(shown) > 200:
        print(f"  … and {len(shown) - 200} more", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
