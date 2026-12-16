"""Club logos for the site: each club's mark as a square, written to static/logos/<club id>.svg or .png, and
static/logos/index.json, which sejmomat/clubs.py reads (LOGOS).

    python tools/logos/make.py

Needs ImageMagick (`magick`) to look at the SVG logos' colours. Sources are in tools/logos/src/ (where each came
from and its licence: tools/logos/README.md). For each logo:

- a mark beside the party's name (KO's heart, PSL's clover) is cut down to the mark (CROP);
- a picture on a plain white background (the Sejm API's) loses the white around the mark, so the mark stands on the
  page as the others do;
- the empty margin is trimmed, so the mark fills its square, then it is centred in the square;
- its colours are measured against the light and the dark page: where too little of it stands out from one of them
  (PiS's navy on the dark page; a logo that fills its own square, like Razem's, is never measured), the site puts it on a tile of the opposite colour in that theme only ("tile" in
  index.json: "dark" or "light", the theme that needs one). Everywhere else the logo stands on the page by itself,
  which is what lets one be told from another at a glance.

Run it after adding or changing a source; a club also needs a source file here to be listed.
"""
import json
import re
import subprocess
import sys
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
SRC = Path(__file__).resolve().parent / "src"
OUT = ROOT / "static" / "logos"
SIZE = 256   # a raster's side in pixels: four times the largest size the site shows (64 px)

# The part of a source to keep, as fractions of its width and height (left, top, right, bottom); a club not
# listed keeps the whole picture. Measured on the sources: where the mark ends and the name begins.
CROP = {
    "KO": (0, 0, 0.305, 1),              # the heart, not "Koalicja Obywatelska"
    "PSL-TD": (0, 0, 0.307, 1),          # the clover, not "PSL"
    "Polska2050": (0, 0, 0.221, 1),      # the "2050" mark, not "Polska 2050 Rzeczypospolitej Polskiej"
    "Konfederacja_KP": (0.093, 0.222, 0.219, 0.786),   # the coat of arms, not "Konfederacja Korony Polskiej"
    "RozwojPlus": (0.002, 0, 0.386, 0.997),            # the mark, not the name
}

# The page behind a logo in each theme: the lightest of the dark surfaces and the light page (static/style.css,
# klasyczny.css, neon.css), so a logo that passes here passes on all of them.
PAGES = {"light": (251, 250, 248), "dark": (28, 28, 31)}
# A pixel stands out from the page when it is clearly lighter or darker (WCAG's contrast ratio, 1 to 21, at least
# CONTRAST) or clearly another colour (CIE76 colour distance at least DELTA_E). Both are needed: Polska 2050's yellow on
# white has a ratio of only 1.6 but a distance of 83, and is plain to see; PiS's navy on the dark page, ratio 1.55 and
# distance 45, is not. Rozwój Plus's light grey on white: 1.27 and 9.
CONTRAST = 2.2
DELTA_E = 60
STANDS_OUT = 0.5  # a logo needs no tile in a theme when at least this share of its visible pixels stands out
OWN_GROUND = 0.9  # a logo that covers this share of its own square has a background of its own (Razem's red square)


def luminance(rgb):
    def ch(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def lab(rgb):
    """CIE L*a*b* of an sRGB colour (D65)."""
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb[:3])
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def distance(a, b):
    return sum((p - q) ** 2 for p, q in zip(lab(a), lab(b))) ** 0.5


def visible(pixel, page):
    return contrast(pixel, page) >= CONTRAST or distance(pixel, page) >= DELTA_E


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def tiles(im):
    """The themes whose page this logo (RGBA, trimmed to its mark) does not stand out from: [], ["dark"], ["light"]
    or both. A logo that fills its own square (Razem, Konfederacja) is read against its own background, not the
    page's, so it never needs one."""
    small = im.copy()
    small.thumbnail((96, 96))
    data = list(small.get_flattened_data() if hasattr(small, "get_flattened_data") else small.getdata())
    px = [p for p in data if p[3] > 128]
    if not px or sum(p[3] > 200 for p in data) / len(data) >= OWN_GROUND:
        return []
    need = []
    for theme, page in PAGES.items():
        share = sum(visible(p, page) for p in px) / len(px)
        if share < STANDS_OUT:
            need.append(theme)
    return need


def clear_white(im):
    """A picture on a plain white background (all four corners near white) with the white joined to its edges
    made transparent; the white inside the mark stays."""
    w, h = im.size
    corners = [im.getpixel(xy) for xy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
    if not all(c[3] > 200 and min(c[:3]) > 235 for c in corners):
        return im
    # what is white in all three channels, filled from the corners
    rgb = im.convert("RGB").split()
    allwhite = ImageChops.multiply(ImageChops.multiply(*[c.point(lambda v: 255 if v > 230 else 0) for c in rgb[:2]]),
                                   rgb[2].point(lambda v: 255 if v > 230 else 0))
    filled = allwhite.copy()
    for xy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        ImageDraw.floodfill(filled, xy, 128)
    mask = filled.point(lambda v: 255 if v == 128 else 0)
    out = im.copy()
    alpha = ImageChops.subtract(out.getchannel("A"), mask)
    out.putalpha(alpha)
    return out


def square_png(im):
    side = max(im.size)
    sq = Image.new("RGBA", (side, side), (255, 255, 255, 0))
    sq.alpha_composite(im, ((side - im.width) // 2, (side - im.height) // 2))
    return sq


def render_svg(path, width):
    """The SVG drawn by ImageMagick at `width` px (only to measure it: the site serves the SVG itself)."""
    png = subprocess.run(["magick", "-background", "none", "-density", "300", str(path), "-resize", f"{width}x",
                          "png:-"], capture_output=True, check=True).stdout
    return Image.open(BytesIO(png)).convert("RGBA")


def svg(club, path):
    text = path.read_text(encoding="utf-8")
    root = re.search(r"<svg\b[^>]*>", text, re.S)
    head = root.group(0)
    x0, y0, w, h = [float(v) for v in re.split(r"[\s,]+", re.search(r'viewBox\s*=\s*"([^"]*)"', head).group(1).strip())]
    l, t, r, b = CROP.get(club, (0, 0, 1, 1))
    # trim the margin: the drawing's own extent inside the crop, measured on a render
    im = render_svg(path, 1000)
    sx, sy = im.width / w, im.height / h
    box = (round(l * im.width), round(t * im.height), round(r * im.width), round(b * im.height))
    part = im.crop(box)
    bbox = part.getchannel("A").point(lambda v: 255 if v > 16 else 0).getbbox()
    if bbox:
        left, top = x0 + (box[0] + bbox[0]) / sx, y0 + (box[1] + bbox[1]) / sy
        right, bottom = x0 + (box[0] + bbox[2]) / sx, y0 + (box[1] + bbox[3]) / sy
        part = part.crop(bbox)
    else:
        left, top, right, bottom = x0 + l * w, y0 + t * h, x0 + r * w, y0 + b * h
    side = max(right - left, bottom - top)
    x, y = (left + right - side) / 2, (top + bottom - side) / 2
    # the root's own size and viewBox go; the square's take their place (an <img> clips the rest)
    new = re.sub(r'\s(width|height|viewBox|preserveAspectRatio)\s*=\s*"[^"]*"', "", head)
    new = new[:-1].rstrip("/").rstrip() + f' viewBox="{x:.3f} {y:.3f} {side:.3f} {side:.3f}" width="{SIZE}" height="{SIZE}">'
    out = OUT / f"{club}.svg"
    out.write_text(text[:root.start()] + new + text[root.end():], encoding="utf-8")
    return out, tiles(part)


def raster(club, path):
    im = Image.open(path).convert("RGBA")
    l, t, r, b = CROP.get(club, (0, 0, 1, 1))
    im = im.crop((round(l * im.width), round(t * im.height), round(r * im.width), round(b * im.height)))
    im = clear_white(im)
    bbox = im.getchannel("A").point(lambda v: 255 if v > 16 else 0).getbbox()
    if bbox:
        im = im.crop(bbox)
    sq = square_png(im)
    if sq.width > SIZE:
        sq = sq.resize((SIZE, SIZE), Image.LANCZOS)   # small sources (the Sejm API's, ~60 px) stay as they are
    out = OUT / f"{club}.png"
    sq.save(out, optimize=True)
    return out, tiles(im)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    index = {}
    for path in sorted(SRC.iterdir()):
        club, ext = path.stem, path.suffix.lower()
        if ext == ".svg":
            out, need = svg(club, path)
        elif ext in (".png", ".jpg", ".gif"):
            out, need = raster(club, path)
        else:
            continue
        index[club] = {"file": out.name, **({"tile": need} if need else {})}
        print(f"{club}: {out.relative_to(ROOT)} ({out.stat().st_size // 1024} KB)"
              + (f", on a tile in the {' and '.join(need)} theme" if need else ""))
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    unknown = set(CROP) - set(index)
    if unknown:
        sys.exit(f"CROP names clubs with no source: {sorted(unknown)}")


if __name__ == "__main__":
    main()
