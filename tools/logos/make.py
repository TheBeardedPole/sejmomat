"""Club logos for the site: each club's mark as a square, written to static/logos/<club id>.svg or .png.

    python tools/logos/make.py

Sources are in tools/logos/src/ (where each came from and its licence: tools/logos/README.md). A logo whose
mark sits beside the party's name (KO's heart, PSL's clover) is cut down to the mark; every logo is then centred
in a square. The site shows them on a white rounded tile (static/style.css, .club-logo), as most logos are drawn
for a white background. Run it after adding or changing a source, and list the club in sejmomat/clubs.py LOGOS.
"""
import re
import sys
from pathlib import Path

from PIL import Image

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


def square(left, top, right, bottom):
    """The smallest square around a box, centred on it."""
    side = max(right - left, bottom - top)
    cx, cy = (left + right) / 2, (top + bottom) / 2
    return cx - side / 2, cy - side / 2, side


def svg(club, path):
    text = path.read_text(encoding="utf-8")
    root = re.search(r"<svg\b[^>]*>", text, re.S)
    head = root.group(0)
    vb = [float(v) for v in re.split(r"[\s,]+", re.search(r'viewBox\s*=\s*"([^"]*)"', head).group(1).strip())]
    x0, y0, w, h = vb
    l, t, r, b = CROP.get(club, (0, 0, 1, 1))
    x, y, side = square(x0 + l * w, y0 + t * h, x0 + r * w, y0 + b * h)
    # the root's own size and viewBox go; the square's take their place (an <img> clips the rest)
    new = re.sub(r'\s(width|height|viewBox|preserveAspectRatio)\s*=\s*"[^"]*"', "", head)
    new = new[:-1].rstrip("/").rstrip() + f' viewBox="{x:.3f} {y:.3f} {side:.3f} {side:.3f}" width="{SIZE}" height="{SIZE}">'
    if head.endswith("/>"):
        raise SystemExit(f"{path}: an empty svg")
    out = OUT / f"{club}.svg"
    out.write_text(text[:root.start()] + new + text[root.end():], encoding="utf-8")
    return out


def raster(club, path):
    im = Image.open(path).convert("RGBA")
    l, t, r, b = CROP.get(club, (0, 0, 1, 1))
    im = im.crop((round(l * im.width), round(t * im.height), round(r * im.width), round(b * im.height)))
    side = max(im.size)
    sq = Image.new("RGBA", (side, side), (255, 255, 255, 0))
    sq.alpha_composite(im, ((side - im.width) // 2, (side - im.height) // 2))
    if side > SIZE:
        sq = sq.resize((SIZE, SIZE), Image.LANCZOS)   # small sources (the Sejm API's, ~60 px) stay as they are
    out = OUT / f"{club}.png"
    sq.save(out, optimize=True)
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for path in sorted(SRC.iterdir()):
        club, ext = path.stem, path.suffix.lower()
        out = svg(club, path) if ext == ".svg" else raster(club, path) if ext in (".png", ".jpg", ".gif") else None
        if out:
            print(f"{club}: {out.relative_to(ROOT)} ({out.stat().st_size // 1024} KB)")
    unknown = set(CROP) - {p.stem for p in SRC.iterdir()}
    if unknown:
        sys.exit(f"CROP names clubs with no source: {sorted(unknown)}")


if __name__ == "__main__":
    main()
