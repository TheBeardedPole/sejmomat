"""The previous look, kept beside the new one (December 2026): the same pages from the same data, at /stary/…

The new look is the site's own: its addresses, its place in search engines and in the site's search. The previous
one is written under stary/ from templates/stary/ and static/stary/, for every page it had. A reader picks it in the
"Wygląd" menu; the choice (localStorage "sejmomat-wyglad" = "stary") is applied by the inline script in each look's
<head>, which opens a page's address in the look the reader chose, its query and #… kept. So a link shared from
either look opens in the reader's own, and stary/ needs no place in the sitemap.

Its templates and scripts are kept as they were: a page added later exists in the new look only.
"""
import hashlib

from .config import STATIC, TEMPLATES

DIR = "stary"
OLD_TEMPLATES = TEMPLATES / DIR


def version():
    """Content version of its style.css and app.js, as build.asset_version() (app.js loads analytics.js with it)."""
    digest = hashlib.sha256()
    for name in ("style.css", "app.js", "analytics.js"):
        digest.update((STATIC / DIR / name).read_bytes())
    return digest.hexdigest()[:10]


def pages(all_pages):
    """Those of build._pages() the previous look has too, with what its templates expect."""
    out = []
    for template, path, extra in all_pages:
        if not (OLD_TEMPLATES / template).exists():
            continue
        if "map_layers" in extra:   # the map's measures it had: the new look adds the clubs' MPs today
            extra = {**extra, "map_layers": [m for m in extra["map_layers"] if m["key"] != "klub"]}
        out.append((template, path, extra))
    return out
