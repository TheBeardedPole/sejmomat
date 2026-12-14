"""The picture laid over the Sejm's stream (tools/livestream.py), drawn with
Pillow, one RGBA frame per video frame: the caption bar (agenda item, topic,
latest vote), the label and logo, the panel with what an amendment changes,
and the fun-fact cards, sports-broadcast style: the card slides in with a
little overshoot, the MP's photo pops, the number counts up, a shine sweeps
across, and it slides out again.

Static parts are drawn once and cached; a frame only redraws what moves.
"""
import io
import math
import re
import sys
import textwrap
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps

# PIL draws rounded rectangles without anti-aliasing: the boards' corners and the pills came out
# stair-stepped on the stream. Here, on RGBA images, a filled one is drawn as a mask at SMOOTH times
# the size, scaled down, and the fill blended in by it: inside exactly as before (replaced), only
# the edge pixels mixed with what is under them.
SMOOTH = 4
_rounded = ImageDraw.ImageDraw.rounded_rectangle


def _smooth_rounded(self, xy, radius=0, fill=None, outline=None, width=1, **kw):
    im = getattr(self, "_image", None)
    if fill is None or outline is not None or im is None or im.mode != "RGBA" or kw:
        return _rounded(self, xy, radius, fill, outline, width, **kw)
    (x0, y0), (x1, y1) = (xy[0], xy[1]) if isinstance(xy[0], (tuple, list)) else ((xy[0], xy[1]), (xy[2], xy[3]))
    bx0, by0 = max(0, math.floor(x0)), max(0, math.floor(y0))
    bx1, by1 = min(im.width, math.ceil(x1) + 1), min(im.height, math.ceil(y1) + 1)
    if bx1 <= bx0 or by1 <= by0:
        return None
    w, h = bx1 - bx0, by1 - by0
    mask = Image.new("L", (w * SMOOTH, h * SMOOTH), 0)
    _rounded(ImageDraw.Draw(mask), ((x0 - bx0) * SMOOTH, (y0 - by0) * SMOOTH, (x1 - bx0 + 1) * SMOOTH - 1, (y1 - by0 + 1) * SMOOTH - 1),
             radius * SMOOTH, fill=255)
    mask = mask.resize((w, h), Image.BOX)
    colour = ImageColor.getrgb(fill) if isinstance(fill, str) else tuple(fill)
    colour = colour + (255,) * (4 - len(colour))
    region = im.crop((bx0, by0, bx1, by1))
    im.paste(Image.composite(Image.new("RGBA", (w, h), colour), region, mask), (bx0, by0))
    return None


ImageDraw.ImageDraw.rounded_rectangle = _smooth_rounded
_polygon = ImageDraw.ImageDraw.polygon


def _smooth_polygon(self, xy, fill=None, outline=None, width=1):
    """A filled polygon the same way (the slanted ends of the cards' and the bar's strips)."""
    im = getattr(self, "_image", None)
    pts = [tuple(p) for p in xy] if xy and isinstance(xy[0], (tuple, list)) else list(zip(xy[0::2], xy[1::2]))
    if fill is None or outline is not None or im is None or im.mode != "RGBA" or not pts:
        return _polygon(self, xy, fill, outline, width)
    bx0, by0 = max(0, math.floor(min(p[0] for p in pts))), max(0, math.floor(min(p[1] for p in pts)))
    bx1, by1 = min(im.width, math.ceil(max(p[0] for p in pts)) + 1), min(im.height, math.ceil(max(p[1] for p in pts)) + 1)
    if bx1 <= bx0 or by1 <= by0:
        return None
    w, h = bx1 - bx0, by1 - by0
    mask = Image.new("L", (w * SMOOTH, h * SMOOTH), 0)
    _polygon(ImageDraw.Draw(mask), [((x - bx0) * SMOOTH + SMOOTH / 2, (y - by0) * SMOOTH + SMOOTH / 2) for x, y in pts], fill=255)
    mask = mask.resize((w, h), Image.BOX)
    colour = ImageColor.getrgb(fill) if isinstance(fill, str) else tuple(fill)
    colour = colour + (255,) * (4 - len(colour))
    region = im.crop((bx0, by0, bx1, by1))
    im.paste(Image.composite(Image.new("RGBA", (w, h), colour), region, mask), (bx0, by0))
    return None


ImageDraw.ImageDraw.polygon = _smooth_polygon

W, H = 1280, 720
CACHE = Path.home() / ".cache" / "sejmomat-live"
PHOTO = "https://api.sejm.gov.pl/sejm/term10/MP/{}/photo"
LOGO = "https://api.sejm.gov.pl/sejm/term10/clubs/{}/logo"   # a club's logo, small, often on white
ACCENT = (29, 95, 196)
YELLOW = (255, 212, 121)
LIGHT_BLUE = (156, 195, 255)
RED, GREEN = (255, 154, 154), (155, 232, 171)
PANEL = (10, 16, 28, 214)
CMP_BOX = (80, 72, W - 80, H - 36)   # a break's comparison: the hall stays visible around it
TEXT_SIZE, TEXT_STEP = 24, 34          # the full-screen amendment: its lines' font size and step
MINI_W, MINI_H = 360, 236              # a vote's result, small, bottom right, once the picture is back
MINI_BOX = (W - 20 - MINI_W, H - 18 - MINI_H, W - 20, H - 18)
CMP_ROWS, CMP_STEP = 214, 50          # its rows: the first label's height in the panel, and the step
BOX_MIN, BOX_MAX = 460, 820   # the caption box in the bottom left: its width, as its text needs
STILL = 1.7          # seconds into its turn after which a card stops moving
CARD_SCALE = 0.7     # cards are drawn at full size, then shrunk, so they stay out of the way
# club colours as on the stats page (the brighter, dark-background set)
# Lewica red and Razem purple (4 December 2026: the two pinks were hard to tell apart on the chamber scene)
CLUBS = {"KO": "#f07a45", "PiS": "#4a90e8", "RozwojPlus": "#22c08a", "Polska2050": "#f2b01c", "Polska2050-TD": "#f2b01c",
         "PSL-TD": "#2aa52a", "Lewica": "#dc2f3c", "Konfederacja": "#8f84ee", "Centrum": "#b39af0", "Razem": "#a23bd0",
         "Demokracja": "#79acc4", "Republikanie": "#5a86d8", "Konfederacja_KP": "#a99cf0", "Kukiz15": "#9a9a9a"}


# the governing coalition (as in sejmomat/stats.py); every other club is in opposition,
# independents are neither
COALITION = {"KO", "Lewica", "Polska2050", "Polska2050-TD", "Centrum", "PSL-TD"}


def side(club):
    if not club or club.startswith("niez"):
        return None
    return "Koalicja" if club in COALITION else "Opozycja"


OPPOSITION_PILL = (54, 64, 86)   # solid: the tag must not show the video through it


def pill(d, x, cy, text, font, fill, fg="white", h=None, outline=None):
    """A pill of fixed height centred on cy, its text's capitals centred in it whatever the
    letters (a box drawn round the ink sat "KO" and "PSL-TD" differently); returns its right edge."""
    h = h or round(font.size * 1.6)
    pad = round(h * 0.38)
    w = font.getlength(text)
    top, bottom = round(cy - h / 2), round(cy - h / 2) + h
    d.rounded_rectangle((x, top, x + w + 2 * pad, bottom), h // 2, fill=fill, outline=outline, width=2 if outline else 0)
    cap = font.getbbox("H")
    d.text((x + pad, cy + (cap[3] - cap[1]) / 2), text, font=font, fill=fg, anchor="ls")
    return x + w + 2 * pad


def club_chip(d, x, cy, club, font, tag_font, now=None, role=None, name=None):
    """A club's pill in its colour, then a "Koalicja"/"Opozycja" one, then an MP's government role
    ("Wicemin. · MON"), then, for a past day when the MP has since moved, "(obecnie: <club>)", all
    centred on cy; returns where they end."""
    h = round(font.size * 1.6)
    # no club (a minister from outside the Sejm, party unknown): the role alone
    label = club_short(club, name) if club and club.startswith("niez") else club   # gendered for an independent
    end = pill(d, x, cy, label, font, club_colour(club) + (255,), h=h) if club else x - 8
    s_ = side(club) if club else None
    if s_:
        coalition = s_ == "Koalicja"
        end = pill(d, end + 8, cy, s_.upper(), tag_font, (255, 255, 255, 255) if coalition else OPPOSITION_PILL + (255,),
                   fg=(12, 20, 36) if coalition else "white", h=h,
                   outline=None if coalition else (150, 162, 186, 255))
    if role:
        h_ = round(font.size * 1.6)
        end = pill(d, end + 8, cy, role.upper(), tag_font, (224, 183, 90, 255), fg=(12, 20, 36), h=h_)
    if now:
        note = f"(obecnie: {now})"
        d.text((end + 10, cy), note, font=font, fill=LIGHT_BLUE, anchor="lm")
        end = d.textbbox((end + 10, cy), note, font=font, anchor="lm")[2]
    return end


def mix(a, b, k):
    """Colour a moved k of the way towards b (solid, so it can be drawn without holes)."""
    return tuple(round(x + (y - x) * k) for x, y in zip(a, b))


def club_colour(club):
    h = CLUBS.get(club, "#7d8794").lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def ease_out_back(x, s=1.70158):
    x -= 1
    return x * x * ((s + 1) * x + s) + 1


def ease_in(x):
    return x * x * x


def ease_out(x):
    return 1 - (1 - x) ** 3


# a club's id as the lineup shows it (the board writes the API's ids: "Konfederacja_KP", "niez.")
CLUB_SHOW = {"Konfederacja_KP": "Konf. KP", "Polska2050": "Polska 2050", "Polska2050-TD": "Polska 2050",
             "RozwojPlus": "Rozwój Plus"}
# men's first names ending in -a (every other such name in the term is a woman's: 54 of them, and none of the
# 78 others, 4 December 2026)
MALE_A = {"Kuba", "Barnaba", "Kosma", "Bonawentura", "Jarema", "Dyzma", "Sasza"}


def is_woman(name):
    """Whether an MP is a woman, from the first name (Polish women's names end in -a)."""
    first = (name or "").split()[0] if (name or "").split() else ""
    return first.endswith("a") and first not in MALE_A


def club_short(club, name=None):
    """A club as the stream writes it; an independent "niezrzeszona" or "niezrzeszony" by the MP's name."""
    if club and club.startswith("niez"):
        return "niezrzeszona" if is_woman(name) else "niezrzeszony"
    return CLUB_SHOW.get(club, club)


def clamp(x):
    return max(0.0, min(1.0, x))


MARQUEE_SPEED = 60   # pixels a second: a bar line too long for the box scrolls this fast
VF_FONT = Path(__file__).resolve().parent / "fonts" / "NotoSans-VF.ttf"
# the speaker card (Overlay.speaker_base, 3 December 2026): its size, and the colours it adds
CARD_W, CARD_TOP, CARD_BAND, TIMER_W = 820, 128, 40, 150   # 820: ends before the pop-up cards (bottom right)
CARD_WIDE = W - 40                                          # a new speaker's introduction: the card across the picture
PATH_ROW = 34                                               # a row of a club changer's path (Overlay.club_path)
NAVY = (12, 20, 36)
BAND_BG = (28, 40, 62)
MUTED_TXT = (140, 152, 172)
TIMER_BLUE = (120, 190, 255)
OVER_RED = (226, 76, 70)
SCENE_RULE = (44, 58, 86)      # the break and vote scenes' line under the heading: solid, a lighter navy


class Overlay:
    credit = None   # the break music's credit, shown on break screens while it plays (livestream.py)

    def __init__(self, bold, regular, logo, label):
        self._fonts = {}
        self._marquee = []
        self.bold_path, self.regular_path = bold, regular
        self.logo = None
        if logo and Path(logo).exists():
            im = Image.open(logo).convert("RGBA")
            self.logo = im.resize((round(im.width * 30 / im.height), 30), Image.LANCZOS)
        self.label = label
        self._base = (None, None)
        self._bar_top = H - 160
        self._lineups = {}
        self._panels = {}
        self._cards = {}
        self._photos = {}
        self._stills = {}       # cards in their still middle part, drawn once
        self._last = (None, None)   # (what the last frame showed, its bytes)

    def font(self, size, bold=False):
        key = (size, bold)
        if key not in self._fonts:
            self._fonts[key] = ImageFont.truetype(self.bold_path if bold else self.regular_path, size)
        return self._fonts[key]

    def vfont(self, size, weight="Regular"):
        """Noto Sans at a named weight ("Regular", "Medium", "SemiBold", "Bold") from the variable font
        shipped in tools/fonts (the server's own has no SemiBold); the plain fonts if it cannot be used."""
        key = ("vf", size, weight)
        if key not in self._fonts:
            try:
                f = ImageFont.truetype(str(VF_FONT), size)
                f.set_variation_by_name(weight)
            except Exception:
                f = self.font(size, weight in ("SemiBold", "Bold"))
            self._fonts[key] = f
        return self._fonts[key]

    @staticmethod
    def spaced(d, x, y, text, font, fill, track=1.5, anchor="lm"):
        """Letter-spaced capitals (the small labels: NA MÓWNICY, PROWADZI, PUNKT 30); returns where they end."""
        for ch in text:
            d.text((x, y), ch, font=font, fill=fill, anchor=anchor)
            x += font.getlength(ch) + track
        return x - track

    # ---- the caption box, the label and the logo: redrawn only when the text changes
    def fit(self, text, font, width):
        """The text, cut short with "…" to fit the width."""
        if font.getlength(text) <= width:
            return text
        while text and font.getlength(text + "…") > width:
            text = text[:-1]
        return text.rstrip(" ·,:") + "…"

    def name_fit(self, name, size, width, smallest=None):
        """An MP's name that fits the width: in full; else without middle names ("Magdalena
        Małgorzata Kołodziejczak" -> "Magdalena Kołodziejczak"); else smaller, down to
        `smallest`; else cut short. Returns (text, font)."""
        parts = name.split()
        tries = [name] + ([f"{parts[0]} {' '.join(parts[2:])}" if parts[1].lower() == "vel" else f"{parts[0]} {parts[-1]}"]
                          if len(parts) > 2 else [])
        # "Szymon Szynkowski vel Sęk": the double surname is kept whole
        if len(parts) > 3 and "vel" in [p.lower() for p in parts]:
            i = [p.lower() for p in parts].index("vel")
            tries = [name, f"{parts[0]} {' '.join(parts[i - 1:])}"]
        smallest = smallest or round(size * 0.8)
        for s_ in range(size, smallest - 1, -1):
            f = self.vfont(s_, "Bold")
            for t in tries:
                if f.getlength(t) <= width:
                    return t, f
        f = self.font(smallest, True)
        return self.fit(tries[-1], f, width), f

    def wrap(self, text, font, width, lines=2):
        """The text in at most `lines` lines of the width, the last cut short if need be."""
        out, words = [], text.split()
        while words and len(out) < lines - 1:
            n = len(words)
            while n > 1 and font.getlength(" ".join(words[:n])) > width:
                n -= 1
            out.append(" ".join(words[:n]))
            words = words[n:]
        if words:
            out.append(self.fit(" ".join(words), font, width))
        return out

    def base(self, item, topic, vote, chip=None, note=None, chair=None, role=None):
        """A lower third in the bottom left, in the cards' style: a strip with what is on
        ("Punkt 17", "Na mównicy"), then the headline (the item, or the speaker with their
        club's chip), the topic and the vote. chip: the speaker's club."""
        key = (item, topic, vote, chip, note, chair, role)
        if self._base[0] == key:
            return self._base[1]
        self._marquee = []   # lines too long for the box: they scroll (frame), not drawn here
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        first = item.split("\n")[0]
        if chip or role:   # a speaker: an MP (their club) or a minister (their role)
            kicker, headline = "Na mównicy", first
        elif " · " in first:
            kicker, headline = first.split(" · ", 1)
        else:
            kicker, headline = "Debata", first
        # the speaker card's type (speaker_base): SemiBold headline, spaced capitals for the kicker
        f_head, f_line, f_kick = self.vfont(21, "SemiBold"), self.vfont(16), self.vfont(12, "Bold")
        pad, top = 20, 44
        lines = [(t, f_line, c) for t, c in ((topic, LIGHT_BLUE), (vote, YELLOW)) if t and t.strip()]
        tags = 0
        if chip or role:
            # the chip and tag, drawn off-image first to measure them
            tags = club_chip(ImageDraw.Draw(Image.new("RGBA", (900, 40))), 0, 20, chip, self.font(16, True), self.font(13, True), note, role, headline) + 16
        want = max([f_head.getlength(headline) + tags] + [f.getlength(t) for t, f, _ in lines])
        f_chair = self.font(13, True)
        if chair:   # the kicker's line holds, at its right end, who runs the sitting
            want = max(want, sum(f_kick.getlength(c) + 1.6 for c in kicker.upper()) + 40 + 24 + 90 + self.vfont(13, "SemiBold").getlength(chair))
        width = round(min(BOX_MAX, max(BOX_MIN, want + 2 * pad + 2)))
        inner = width - 2 * pad
        # a long agenda item takes two lines; a speaker's name one, with the chip after it
        heads = [self.fit(headline, f_head, inner - tags)] if chip else self.wrap(headline, f_head, inner)
        # an item's name too long for its two lines: on one line that scrolls, rather than cut short
        long_head = not chip and heads and heads[-1].endswith("…") and not headline.endswith("…")
        if long_head:
            heads = [""]
        height = top + 30 * len(heads) + 2 + 24 * len(lines) + 12
        x0, y0 = 20, H - height - 18
        self._bar_top = y0   # the lineup (lineup()) stands on the bar
        box = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        b = ImageDraw.Draw(box)
        colour = club_colour(chip) if chip else ACCENT
        b.rounded_rectangle((0, 0, width - 1, height - 1), 16, fill=NAVY + (245,))
        kick = kicker.upper()
        # the kicker as spaced capitals (no strip behind it), a coloured edge on the left as on the speaker card
        b.rounded_rectangle((0, 0, 10, height - 1), 5, fill=colour + (255,))
        sw = self.spaced(b, pad, 18, kick, f_kick, LIGHT_BLUE, track=1.6) + 24
        if chair:   # as on the speaker card: PROWADZI in spaced capitals, the name, the club muted
            m = re.match(r"Obrady prowadzi: (?:wice)?marszałek (.+?)(?: · (.+))?$", chair)
            name, club = (m[1], m[2]) if m else (chair, None)
            fn, fc, fl = self.vfont(13, "SemiBold"), self.vfont(12), self.vfont(11, "Bold")
            x = width - pad
            if club:
                x -= fc.getlength(club)
                b.text((x, 18), club, font=fc, fill=MUTED_TXT, anchor="lm")
                x -= 7
            label_w = sum(fl.getlength(c) + 1.4 for c in "PROWADZI") + 8
            name = self.fit(name, fn, max(40, x - sw - label_w))
            x -= fn.getlength(name)
            b.text((x, 18), name, font=fn, fill=(225, 232, 245), anchor="lm")
            self.spaced(b, x - label_w, 18, "PROWADZI", fl, MUTED_TXT, track=1.4)
        y = top
        for line in heads:
            b.text((pad, y), line, font=f_head, fill="white")
            y += 30
        if long_head:
            gap = "     ·     "
            period = round(f_head.getlength(headline + gap))
            strip = Image.new("RGBA", (2 * period + inner, 30), (0, 0, 0, 0))
            ImageDraw.Draw(strip).text((0, 0), headline + gap + headline + gap + headline, font=f_head, fill="white")
            self._marquee.append((strip, x0 + pad, y0 + top, round(inner), period))
        if chip or role:
            # on the name's line, centred on its capitals, a little apart from it
            cap = f_head.getbbox("H")
            club_chip(b, pad + round(f_head.getlength(heads[0])) + 16, top + (cap[1] + cap[3]) / 2, chip,
                      self.font(16, True), self.font(13, True), note, role, headline)
        y += 2
        for text, f, c in lines:
            if f.getlength(text) <= inner:
                b.text((pad, y), text, font=f, fill=c)
            else:
                # too long: a strip of it twice over, a window of which moves along (frame)
                gap = "     ·     "
                period = round(f.getlength(text + gap))
                strip = Image.new("RGBA", (2 * period + inner, 24), (0, 0, 0, 0))
                ImageDraw.Draw(strip).text((0, 0), text + gap + text + gap + text, font=f, fill=c)
                self._marquee.append((strip, x0 + pad, y0 + y, round(inner), period))
            y += 24
        im.alpha_composite(box, (x0, y0))
        f = self.font(18)
        box = d.textbbox((28, 24), self.label, font=f)
        d.rounded_rectangle((box[0] - 8, box[1] - 7, box[2] + 8, box[3] + 7), 6, fill=(0, 0, 0, 153))
        d.text((28, 24), self.label, font=f, fill="white")
        if self.logo:
            im.alpha_composite(self.logo, (W - self.logo.width - 24, 22))
        self._base = (key, im)
        return im

    # ---- the speaker card: the bar while someone has the floor (3 December 2026 redesign)
    def speaker_base(self, sp):
        """The card for a speaker, bottom left, in place of base()'s box: the club's edge, the photo (or
        initials), NA MÓWNICY with the chair on the right, the name with the club's pills, the facts as
        labels over values, and a band below with the agenda item (PUNKT 30 in spaced capitals, the title,
        an outlined DRUK tag); the right-hand column is left for timer(). sp: {"name", "club", "note", "role", "mp",
        "facts": [(label, value)], "band": (tag, title, print) or None, "chair": (name, club) or None}.
        Drawn once per content, like base()."""
        key = ("speaker", sp["name"], sp.get("club"), sp.get("note"), sp.get("role"), sp.get("mp"),
               tuple(sp.get("facts") or ()), sp.get("band"), sp.get("chair"), sp.get("width"), tuple(sp.get("extra") or ()))
        if self._base[0] == key:
            return self._base[1]
        self._marquee = []
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        band = sp.get("band")
        h = CARD_TOP + (CARD_BAND if band else 0)
        # sp["width"]: wider while a new speaker is introduced (CARD_WIDE), with sp["extra"] facts beside the name
        x0, y0, w = 20, H - 18 - h, sp.get("width") or CARD_W
        self._bar_top = y0
        self._timer_box = (x0 + w - TIMER_W, y0, x0 + w, y0 + CARD_TOP)
        colour = club_colour(sp["club"]) if sp.get("club") else ACCENT
        d.rounded_rectangle((x0, y0, x0 + w, y0 + h), 18, fill=NAVY + (245,))
        if band:
            d.rounded_rectangle((x0, y0 + CARD_TOP, x0 + w, y0 + h), 18, fill=BAND_BG + (250,))
            d.rectangle((x0, y0 + CARD_TOP, x0 + w, y0 + CARD_TOP + 18), fill=BAND_BG + (250,))
        d.rounded_rectangle((x0, y0, x0 + 12, y0 + CARD_TOP), 6, fill=colour + (255,))
        # the photo, or the initials on the club's colour (a minister from outside the Sejm)
        px, py, pw, ph = x0 + 28, y0 + (CARD_TOP - 112) // 2, 92, 112
        photo = self.photo(sp["mp"]) if sp.get("mp") else None
        if photo:
            scale = max(pw / photo.width, ph / photo.height)
            pic = photo.resize((round(photo.width * scale), round(photo.height * scale)), Image.LANCZOS)
            pic = pic.crop(((pic.width - pw) // 2, 0, (pic.width - pw) // 2 + pw, ph)).convert("RGBA")
            mask = Image.new("L", (pw, ph), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, pw - 1, ph - 1), 12, fill=255)
            pic.putalpha(mask)
            im.alpha_composite(pic, (px, py))
        else:
            d.rounded_rectangle((px, py, px + pw, py + ph), 12, fill=mix(colour, NAVY, 0.35) + (255,))
            initials = "".join(part[0] for part in sp["name"].split()[:2] if part).upper()
            d.text((px + pw / 2, py + ph / 2), initials, font=self.vfont(34, "Bold"), fill="white", anchor="mm")
        tx, rx = x0 + 136, x0 + w - TIMER_W
        self.spaced(d, tx, y0 + 22, "NA MÓWNICY", self.vfont(12, "Bold"), LIGHT_BLUE)
        chair = sp.get("chair")
        if chair:   # right-aligned before the timer's column, a little above the kicker's line
            name, club = chair
            fn, fc, fl = self.vfont(13, "SemiBold"), self.vfont(12), self.vfont(11, "Bold")
            cy = y0 + 17
            x = rx - 18
            if club:
                x -= fc.getlength(club)
                d.text((x, cy), club, font=fc, fill=MUTED_TXT, anchor="lm")
                x -= 7
            x -= fn.getlength(name)
            d.text((x, cy), name, font=fn, fill=(225, 232, 245), anchor="lm")
            x -= sum(fl.getlength(c) + 1.4 for c in "PROWADZI") + 8
            self.spaced(d, x, cy, "PROWADZI", fl, MUTED_TXT, track=1.4)
        # the club's pills measured off-image first, so the name gets all the room that is left; a name
        # still too long loses middle names, then shrinks a little, then is cut (name_fit)
        chips_w = 0
        if sp.get("club") or sp.get("role"):
            chips_w = club_chip(ImageDraw.Draw(Image.new("RGBA", (900, 40))), 0, 20, sp.get("club"), self.font(16, True),
                                self.font(13, True), sp.get("note"), sp.get("role"), sp.get("name")) + 16
        name, f_name = self.name_fit(sp["name"], 30, rx - tx - 24 - chips_w, smallest=24)
        d.text((tx, y0 + 54), name, font=f_name, fill="white", anchor="lm")
        chips_end = tx + f_name.getlength(name)
        if sp.get("club") or sp.get("role"):
            chips_end = club_chip(d, tx + f_name.getlength(name) + 16, y0 + 55, sp.get("club"), self.font(16, True),
                                  self.font(13, True), sp.get("note"), sp.get("role"), sp.get("name"))
        extra = sp.get("extra") or ()
        if extra:   # the introduction's figures: a label, then a large number filling down to the facts' row
            f_lab, f_val = self.vfont(11, "Bold"), self.vfont(34, "Bold")
            widths = [max(sum(f_lab.getlength(c) + 1.0 for c in lab), f_val.getlength(val)) for lab, val in extra]
            x = max(chips_end + 40, rx - 28 - sum(widths) - 36 * (len(widths) - 1))
            for (lab, val), wd in zip(extra, widths):
                if x + wd > rx - 20:
                    break
                self.spaced(d, x, y0 + 50, lab, f_lab, MUTED_TXT, track=1.0)
                d.text((x, y0 + 84), val, font=f_val, fill="white", anchor="lm")
                x += wd + 36
        x = tx
        f_lab, f_val = self.vfont(11, "Bold"), self.vfont(16, "SemiBold")
        for label, value in sp.get("facts") or ():
            lw = sum(f_lab.getlength(c) + 1.0 for c in label)
            value = self.fit(value, f_val, rx - x - 20)
            if x + max(lw, 30) > rx - 20:
                break
            self.spaced(d, x, y0 + 90, label, f_lab, MUTED_TXT, track=1.0)
            d.text((x, y0 + 108), value, font=f_val, fill="white", anchor="lm")
            x += max(lw, f_val.getlength(value)) + 34
        d.line((rx, y0 + 18, rx, y0 + CARD_TOP - 18), fill=(255, 255, 255, 40), width=1)
        if band:
            tag, title, printed = band
            by = y0 + CARD_TOP + CARD_BAND // 2
            x = x0 + 22
            if tag:   # letter-spaced capitals in light blue, no box (chosen 3 December 2026)
                x = self.spaced(d, x + 6, by, tag, self.vfont(12, "Bold"), TIMER_BLUE, track=1.6) + 14
            ft = self.vfont(16, "SemiBold")
            right = x0 + w - 22
            if printed:
                fp = self.vfont(12, "SemiBold")
                pt = printed.upper()
                pw_ = fp.getlength(pt) + 18
                d.rounded_rectangle((right - pw_, by - 11, right, by + 11), 6, outline=(120, 140, 170), width=1)
                d.text((right - pw_ + 9, by), pt, font=fp, fill=(170, 184, 206), anchor="lm")
                right -= pw_ + 14
            inner = round(right - x)
            if title and ft.getlength(title) <= inner:
                d.text((x, by), title, font=ft, fill="white", anchor="lm")
            elif title:   # too long for the band: it scrolls (frame), as the bar's lines do
                gap = "     ·     "
                period = round(ft.getlength(title + gap))
                strip = Image.new("RGBA", (2 * period + inner, 26), (0, 0, 0, 0))
                ImageDraw.Draw(strip).text((0, 13), title + gap + title + gap + title, font=ft, fill="white", anchor="lm")
                self._marquee.append((strip, round(x), round(by - 13), inner, period))
        f = self.font(18)
        box = d.textbbox((28, 24), self.label, font=f)
        d.rounded_rectangle((box[0] - 8, box[1] - 7, box[2] + 8, box[3] + 7), 6, fill=(0, 0, 0, 153))
        d.text((28, 24), self.label, font=f, fill="white")
        if self.logo:
            im.alpha_composite(self.logo, (W - self.logo.width - 24, 22))
        self._base = (key, im)
        return im

    def point_base(self, pt):
        """The card while nobody has the floor (the speaker card's sibling): the item's tag in spaced
        capitals with the chair on the right, its subject as the headline (up to two lines), and facts as
        labels over values (DRUK, HARMONOGRAM, OSTATNIE GŁOSOWANIE). pt: {"tag", "title", "facts":
        [(label, value)], "chair": (name, club) or None}. Drawn once per content."""
        key = ("point", pt.get("tag"), pt.get("title"), tuple(pt.get("facts") or ()), pt.get("chair"))
        if self._base[0] == key:
            return self._base[1]
        self._marquee = []
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        f_head = self.vfont(23, "SemiBold")
        x0, w = 20, CARD_W
        heads = self.wrap(pt.get("title") or "", f_head, w - 60, lines=2) if pt.get("title") else []
        facts = pt.get("facts") or []
        h = 44 + 32 * len(heads) + (52 if facts else 0) + 14
        y0 = H - 18 - h
        self._bar_top, self._timer_box = y0, None
        d.rounded_rectangle((x0, y0, x0 + w, y0 + h), 18, fill=NAVY + (245,))
        d.rounded_rectangle((x0, y0, x0 + 12, y0 + h), 6, fill=ACCENT + (255,))
        tx = x0 + 34
        end = self.spaced(d, tx, y0 + 22, (pt.get("tag") or "OBRADY").upper(), self.vfont(12, "Bold"), LIGHT_BLUE, track=1.6)
        if pt.get("chair"):
            name, club = pt["chair"]
            fn, fc, fl = self.vfont(13, "SemiBold"), self.vfont(12), self.vfont(11, "Bold")
            x = x0 + w - 24
            if club:
                x -= fc.getlength(club)
                d.text((x, y0 + 20), club, font=fc, fill=MUTED_TXT, anchor="lm")
                x -= 7
            label_w = sum(fl.getlength(c) + 1.4 for c in "PROWADZI") + 8
            name = self.fit(name, fn, max(40, x - end - 30 - label_w))
            x -= fn.getlength(name)
            d.text((x, y0 + 20), name, font=fn, fill=(225, 232, 245), anchor="lm")
            self.spaced(d, x - label_w, y0 + 20, "PROWADZI", fl, MUTED_TXT, track=1.4)
        y = y0 + 44
        for line in heads:
            d.text((tx, y + 14), line, font=f_head, fill="white", anchor="lm")
            y += 32
        x = tx
        f_lab, f_val = self.vfont(11, "Bold"), self.vfont(16, "SemiBold")
        for label, value in facts:
            lw = sum(f_lab.getlength(c) + 1.0 for c in label)
            value = self.fit(value, f_val, x0 + w - 24 - x)
            if x + max(lw, 30) > x0 + w - 24:
                break
            self.spaced(d, x, y + 12, label, f_lab, MUTED_TXT, track=1.0)
            d.text((x, y + 31), value, font=f_val, fill="white", anchor="lm")
            x += max(lw, f_val.getlength(value)) + 34
        f = self.font(18)
        box = d.textbbox((28, 24), self.label, font=f)
        d.rounded_rectangle((box[0] - 8, box[1] - 7, box[2] + 8, box[3] + 7), 6, fill=(0, 0, 0, 153))
        d.text((28, 24), self.label, font=f, fill="white")
        if self.logo:
            im.alpha_composite(self.logo, (W - self.logo.width - 24, 22))
        self._base = (key, im)
        return im

    def timer(self, im, spoken, total=None):
        """The speech's clock, in the card's right-hand column: CZAS WYSTĄPIENIA 2:18, counting up from
        when the speaker began (always known, so the column is never empty). With the time they were
        given (from the board in the hall): a bar of it used and "z 5:00"; past it, PONAD CZAS in red.
        spoken: seconds; total: seconds given, if known. Drawn every second on a copy of the card, which
        itself stays cached."""
        if spoken is None or not getattr(self, "_timer_box", None):
            return
        d = ImageDraw.Draw(im)
        x0, y0, x1, y1 = self._timer_box
        cx, mid = (x0 + x1) / 2, (y0 + y1) / 2
        over = bool(total) and spoken > total
        s = max(0, int(spoken))
        text = f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"
        d.text((cx, mid - 40), "PONAD CZAS" if over else "CZAS WYSTĄPIENIA", font=self.vfont(12, "Bold"),
               fill=OVER_RED if over else MUTED_TXT, anchor="mm")
        d.text((cx, mid - 2), text, font=self.vfont(42 if s < 3600 else 34, "Bold"),
               fill=OVER_RED if over else "white", anchor="mm")
        if total:
            bx0, bx1, by = x0 + 22, x1 - 22, mid + 32
            d.rounded_rectangle((bx0, by, bx1, by + 6), 3, fill=(255, 255, 255, 45))
            share = 1.0 if over else max(0.0, min(1.0, spoken / total))
            if share > 0:
                d.rounded_rectangle((bx0, by, bx0 + max(6, round((bx1 - bx0) * share)), by + 6), 3,
                                    fill=(OVER_RED if over else TIMER_BLUE) + (255,))
            t = int(total)
            d.text((cx, by + 20), f"z {t // 60}:{t % 60:02d}", font=self.vfont(12), fill=MUTED_TXT, anchor="mm")

    # ---- who speaks next, from the agenda board in the hall (tools/live_board.py), standing on the bar
    LINEUP_ROW = 28
    LINEUP_STRIP = 30

    def _lineup_full(self, heads, rows, more, end=None):
        """The lineup unfolded, drawn once per content: the strip ("KOLEJNI MÓWCY"), one row per
        name with their club's dot and name, "i jeszcze N" under them, top down in the order they speak.
        Folded, only its top shows (the strip and the next speaker); unfolding reveals the rows below."""
        key = (heads, tuple(rows), more, end)
        if key in self._lineups:
            return self._lineups[key]
        if len(self._lineups) > 20:
            self._lineups.clear()
        # the speaker card's type (speaker_base): spaced capitals for the heading, SemiBold names
        f_kick, f_name, f_club, f_more = self.vfont(12, "Bold"), self.vfont(17, "SemiBold"), self.vfont(13), self.vfont(14)
        pad = 18
        f_end = self.vfont(12, "SemiBold")
        want = max([sum(f_kick.getlength(c) + 1.6 for c in h.upper()) + 40 + (f_end.getlength(end) + 28 if end else 0) for h in heads] +
                   [24 + f_name.getlength(n) + 10 + f_club.getlength(club_short(c, n) if c else "") for n, c in rows] +
                   [f_more.getlength(more or "")])
        # a little room over the widest line: widths rounded down cut "Tomaszewski" to "Tomaszews…" (3 Dec 2026)
        width = round(min(BOX_MAX - 120, max(300, want + 2 * pad + 12)))
        n = len(rows) + (1 if more else 0)
        height = self.LINEUP_STRIP + n * self.LINEUP_ROW + 10
        im = Image.new("RGBA", (width, height), (0, 0, 0, 0))   # the rows alone: lineup() draws the box
        d = ImageDraw.Draw(im)
        y = self.LINEUP_STRIP + 4
        for i, (name, club) in enumerate(rows):
            cy = y + self.LINEUP_ROW // 2
            colour = club_colour(club) if club else (125, 135, 148)
            d.ellipse((pad, cy - 6, pad + 12, cy + 6), fill=colour + (255,))
            fill = "white" if i == 0 else (215, 222, 235)
            label = club_short(club, name) if club else ""   # by the whole name, before it is cut to fit
            name = self.fit(name, f_name, width - 2 * pad - 24 - (f_club.getlength(label) + 10 if club else 0))
            d.text((pad + 22, cy), name, font=f_name, fill=fill, anchor="lm")
            if club:
                d.text((pad + 22 + f_name.getlength(name) + 10, cy + 1), label, font=f_club, fill=MUTED_TXT, anchor="lm")
            y += self.LINEUP_ROW
        if more:
            d.text((pad + 22, y + self.LINEUP_ROW // 2), more, font=f_more, fill=MUTED_TXT, anchor="lm")
        self._lineups[key] = (im, width, height)
        return self._lineups[key]

    def lineup(self, im, heads, rows, more, unfold, end=None):
        """Laid on `im` above the bar: folded (unfold 0) the strip and the next speaker, unfolded
        (1) every name in `rows` and "i jeszcze N"; in between the box grows upwards. heads: the
        strip's words folded and unfolded ("Następny mówca", "Kolejni mówcy"); end: when the list
        should be over ("koniec pytań ok. 21:40"), at the strip's right end."""
        full, width, height = self._lineup_full(heads, rows, more, end)
        folded = self.LINEUP_STRIP + self.LINEUP_ROW + 10
        e = ease_out(clamp(unfold))
        h = round(folded + (height - folded) * e)
        box = Image.new("RGBA", (width, h), (0, 0, 0, 0))
        b = ImageDraw.Draw(box)
        b.rounded_rectangle((0, 0, width - 1, h - 1), 14, fill=NAVY + (245,))
        # the rows' top part: the next speaker always, those after them as the box grows (upwards: it stands on the bar)
        box.alpha_composite(full.crop((0, self.LINEUP_STRIP, width, h - 6)), (0, self.LINEUP_STRIP))
        # the heading in the speaker card's style: spaced capitals in light blue, no strip behind them
        kick = (heads[1] if e >= 0.5 else heads[0]).upper()
        self.spaced(b, 18, self.LINEUP_STRIP // 2 + 3, kick, self.vfont(12, "Bold"), LIGHT_BLUE, track=1.6)
        if end:
            b.text((width - 16, self.LINEUP_STRIP // 2 + 3), end, font=self.vfont(12, "SemiBold"), fill=MUTED_TXT, anchor="rm")
        im.alpha_composite(box, (20, self._bar_top - h - 8))

    # ---- the panel with what an amendment changes, on a dark background
    def panel(self, head, rows):
        key = (head, tuple(rows))
        if key not in self._panels:
            if len(self._panels) > 50:
                self._panels.clear()
            width, step = 540, 25
            h = 24 + 30 + len(rows) * step + 16
            im = Image.new("RGBA", (width, h), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((0, 0, width - 1, h - 1), 14, fill=PANEL)
            d.rectangle((0, 14, 4, h - 14), fill=YELLOW + (255,))
            d.text((20, 14), head, font=self.font(20, True), fill=YELLOW)
            colours = {"w": (235, 238, 245), "r": RED, "g": GREEN}
            for i, (c, line) in enumerate(rows):
                d.text((20, 50 + i * step), line, font=self.font(19), fill=colours[c])
            self._panels[key] = im
        return self._panels[key]

    # ---- fun-fact cards
    def photo(self, mp):
        if mp in self._photos:
            return self._photos[mp]
        path = CACHE / "photos" / f"{mp}.jpg"
        im = None
        try:
            if path.exists():
                im = Image.open(path).convert("RGB")
            else:
                req = urllib.request.Request(PHOTO.format(mp), headers={"User-Agent": "sejmomat-live"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    data = r.read()
                im = Image.open(io.BytesIO(data)).convert("RGB")
                try:   # kept for the next run; without the cache the photo is still used
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                except OSError:
                    pass
        except Exception as e:
            print(f"no photo for MP {mp}: {e}", file=sys.stderr)
        self._photos[mp] = im
        return im

    def card_photo(self, mp, photo):
        """`photo` cut to the card's 132x166 (the top kept), drawn once per MP."""
        key = ("card", mp)
        if key not in self._photos:
            scale = max(132 / photo.width, 166 / photo.height)
            p = photo.resize((max(1, round(photo.width * scale)), max(1, round(photo.height * scale))), Image.LANCZOS)
            self._photos[key] = p.crop(((p.width - 132) // 2, 0, (p.width - 132) // 2 + 132, 166))
        return self._photos[key]

    def club_logo(self, club):
        """The club's logo from the Sejm's API (kept on disk, as the photos are), or None."""
        key = ("logo", club)
        if key in self._photos:
            return self._photos[key]
        # a better logo kept in the repository (tools/logos/README.md) comes first
        local = Path(__file__).resolve().parent / "logos" / f"{club}.png"
        path = CACHE / "logos" / f"{club}.jpg"
        im = None
        try:
            if local.exists():
                im = Image.open(local).convert("RGBA")
            elif path.exists():
                im = Image.open(path).convert("RGBA")
            else:
                req = urllib.request.Request(LOGO.format(urllib.parse.quote(club)), headers={"User-Agent": "sejmomat-live"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    data = r.read()
                im = Image.open(io.BytesIO(data)).convert("RGBA")
                try:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                except OSError:
                    pass
        except Exception as e:
            print(f"no logo for {club}: {e}", file=sys.stderr)
        self._photos[key] = im
        return im

    def logo_badge(self, club, size):
        """The logo on a white rounded tile `size` px square (logos come on white), or None."""
        logo = self.club_logo(club) if club else None
        if not logo:
            return None
        tile = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        ImageDraw.Draw(tile).rounded_rectangle((0, 0, size - 1, size - 1), round(size * 0.2), fill=(255, 255, 255, 255))
        inner = size - round(size * 0.16)
        scale = min(inner / logo.width, inner / logo.height)
        lg = logo.resize((max(1, round(logo.width * scale)), max(1, round(logo.height * scale))), Image.LANCZOS)
        tile.alpha_composite(lg, ((size - lg.width) // 2, (size - lg.height) // 2))   # a transparent PNG too
        return tile

    def card_head(self, d, width, h, title, colour, right_room=70):
        """A pop-up card's header in the speaker card's style (speaker_base): the club's colour as an
        edge on the left, the title in spaced capitals in light blue, a hairline under it. Replaces the
        slanted title strip (3 December 2026)."""
        d.rounded_rectangle((0, 0, 10, h - 1), 5, fill=colour + (255,))
        text, size = title.upper(), 13
        while size > 10 and sum(self.vfont(size, "Bold").getlength(c) + 1.6 for c in text) > width - 26 - right_room:
            size -= 1
        self.spaced(d, 26, 23, text, self.vfont(size, "Bold"), LIGHT_BLUE, track=1.6)
        d.line((24, 44, width - 24, 44), fill=(255, 255, 255, 34), width=1)

    def scene_edge(self, d, pw, ph, colour=ACCENT):
        """A break scene's heading in the cards' style (card_head, speaker_base): the accent as an edge on the
        left and a solid line under the heading, in place of the gradient strip and the yellow rule (4 Dec 2026).
        The line is opaque, a lighter navy: a see-through one picked up the video and came out speckled."""
        d.rounded_rectangle((0, 0, 12, ph - 1), 6, fill=colour + (255,))
        d.rectangle((36, 97, pw - 36, 98), fill=SCENE_RULE + (255,))

    def club_path(self, d, width, card):
        """The body of a club changer's card ("Ścieżka klubowa"): the name and how many changes, then a
        timeline, a row per club: its colour as a dot on a line, its name, when (one day: the date
        alone), the votes cast in it; the present club lit, "obecnie". card["rows"]: [{"club", "from",
        "to", "votes", "now"}] (renames already merged by the stream), dates as "YYYY-MM-DD"."""
        months = ("sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru")
        day = lambda iso: f"{int(iso[8:10])} {months[int(iso[5:7]) - 1]} {iso[:4]}"
        month = lambda iso: f"{months[int(iso[5:7]) - 1]} {iso[:4]}"
        d.text((26, 66), self.fit(card["name"], self.vfont(22, "SemiBold"), width - 220), font=self.vfont(22, "SemiBold"), fill="white", anchor="lm")
        d.text((width - 24, 66), card["summary"], font=self.vfont(14), fill=MUTED_TXT, anchor="rm")
        top = 44 + 58
        rows = card["rows"]
        line_x = 34
        d.line((line_x, top + PATH_ROW // 2, line_x, top + PATH_ROW * (len(rows) - 1) + PATH_ROW // 2), fill=(70, 84, 110, 255), width=2)
        f_club, f_when, f_votes = self.vfont(17, "SemiBold"), self.vfont(14), self.vfont(13)
        for i, r in enumerate(rows):
            cy = top + i * PATH_ROW + PATH_ROW // 2
            colour = club_colour(r["club"]) if r["club"] != "niez." else (125, 135, 148)
            rad = 8 if r.get("now") else 6
            d.ellipse((line_x - rad, cy - rad, line_x + rad, cy + rad), fill=colour + (255,),
                      outline=(255, 255, 255, 255) if r.get("now") else None, width=2)
            name = club_short(r["club"], card.get("name"))
            d.text((line_x + 20, cy), name, font=f_club, fill="white" if r.get("now") else (215, 222, 235), anchor="lm")
            x = line_x + 20 + f_club.getlength(name) + 12
            when = day(r["from"]) if r["from"][:10] == r["to"][:10] else \
                f"{month(r['from'])} – {'obecnie' if r.get('now') else month(r['to'])}"
            d.text((x, cy), when, font=f_when, fill=LIGHT_BLUE if r.get("now") else MUTED_TXT, anchor="lm")
            d.text((width - 24, cy), f"{r['votes']} gł.", font=f_votes, fill=MUTED_TXT, anchor="rm")

    def seat(self, im, d, width, card):
        """The body of a successor's card ("Mandat po"): the predecessor's photo (grey for one who died in
        office), name and club, the Sejm's reason in its own words, when the seat fell vacant and when the
        speaker took it up. card: {"mp", "name", "club", "reason", "deceased", "date", "since"}, dates ISO."""
        months = ("sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru")
        day = lambda iso: f"{int(iso[8:10])} {months[int(iso[5:7]) - 1]} {iso[:4]}" if iso else ""
        x = 24
        photo = self.photo(card["mp"]) if card.get("mp") else None
        if photo:
            p = self.card_photo(("seat", card["mp"]), photo).resize((96, 120), Image.LANCZOS)
            if card.get("deceased"):
                p = ImageOps.grayscale(p).convert("RGB")
            im.paste(p, (24, 60))
            x = 24 + 96 + 18
        f_name = self.vfont(22, "SemiBold")
        d.text((x, 72), self.fit(card["name"], f_name, width - x - 24), font=f_name, fill="white", anchor="lm")
        if card.get("club"):
            d.text((x, 98), club_short(card["club"], card["name"]), font=self.vfont(15, "SemiBold"),
                   fill=club_colour(card["club"]) if card["club"] != "niez." else MUTED_TXT, anchor="lm")
        reason = card.get("reason") or ""
        for i, line in enumerate(self.wrap(reason[:1].upper() + reason[1:], self.vfont(17), width - x - 24, 3)):
            d.text((x, 124 + i * 23), line, font=self.vfont(17), fill=(222, 228, 238), anchor="lm")
        d.text((24, 206), f"mandat wygasł {day(card.get('date'))}", font=self.vfont(14), fill=MUTED_TXT, anchor="lm")
        if card.get("since"):
            d.text((width - 24, 206), f"objęty {day(card['since'])}", font=self.vfont(14), fill=LIGHT_BLUE, anchor="rm")

    def card_base(self, card):
        """The card without what moves (the number), drawn once. Kept with the card itself: an
        id is reused once its object is gone, and a new speaker's card got the last one's picture."""
        key = id(card)
        hit = self._cards.get(key)
        if hit and hit[0] is card:
            return hit[1]
        # an MP's card with their constituency has a line more
        width, h = 560, 296 if card["kind"] == "mp" and card.get("district") else 268
        if card["kind"] == "seat":   # a successor's predecessor (seat below)
            h = 226
        if card["kind"] == "path":   # a club changer's path: a row per club (club_path below)
            h = 44 + 58 + PATH_ROW * len(card["rows"]) + 16
        if card["kind"] == "ai":
            # a bill's AI summary (tools/live_ai.py): the headline, then the text or the main changes
            # in as many lines as they take (up to nine), the card as tall as that
            f_ai = self.font(20)
            if card.get("points"):
                ai_lines = []
                for pt in card["points"]:
                    got = self.wrap(pt, f_ai, width - 48 - 22, 9)   # each point whole: those that do not fit wait
                    if ai_lines and len(ai_lines) + len(got) > 9:
                        break
                    ai_lines += [("• " if i == 0 else "   ") + line for i, line in enumerate(got)]
            else:
                ai_lines = self.wrap(card["text"], f_ai, width - 48, 9)
            h = 60 + 40 + 27 * len(ai_lines) + 64
        im = Image.new("RGBA", (width, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        colour = club_colour(card.get("club")) if card.get("club") else ACCENT
        d.rounded_rectangle((0, 0, width - 1, h - 1), 16, fill=NAVY + (245,))
        self.card_head(d, width, h, card["title"], colour)
        # the corner: a speaker's club logo on its white tile; "?!" on every other card (and an MP
        # whose club has no logo)
        badge = self.logo_badge(card.get("club"), 36) if card["kind"] in ("mp", "cloud", "path", "seat") and card.get("club") not in (None, "niez.") else None
        if badge:
            im.alpha_composite(badge, (width - 52, 4))
        else:
            d.text((width - 50, 12), "AI" if card["kind"] == "ai" else "?!", font=self.font(20, True), fill=YELLOW)
        if card["kind"] == "path":
            self.club_path(d, width, card)
        elif card["kind"] == "seat":
            self.seat(im, d, width, card)
        elif card["kind"] == "promo":
            # a word about the site: a headline, a line or two, the address in yellow
            d.text((24, 60), card["headline"], font=self.font(28, True), fill="white")
            for i, line in enumerate(textwrap.wrap(card.get("text") or "", 54)[:3]):
                d.text((24, 104 + i * 24), line, font=self.font(18), fill=(205, 212, 225))
            d.text((24, h - 58), card["url"], font=self.font(30, True), fill=YELLOW)
        elif card["kind"] == "ai":
            d.text((24, 58), self.fit(card["headline"], self.font(26, True), width - 48), font=self.font(26, True), fill="white")
            for i, line in enumerate(ai_lines):
                d.text((24, 104 + i * 27), line, font=f_ai, fill=(222, 228, 238))
            d.text((24, h - 44), card["url"], font=self.font(24, True), fill=YELLOW, anchor="lm")
            d.text((24, h - 18), "napisał model językowy na podstawie druku, bez ludzkiej weryfikacji", font=self.font(14), fill=(170, 180, 196), anchor="lm")
        elif card["kind"] == "podium":
            # the fantasy game's three leaders on a podium: first in the middle and highest
            steps = card["places"][:3]
            colours = [(240, 196, 64), (196, 204, 214), (205, 127, 50)]
            heights = [86, 62, 44]
            base_y, step_w = h - 46, 150
            order = [1, 0, 2] if len(steps) >= 2 else [0]
            for slot, i in enumerate(order):
                if i >= len(steps):
                    continue
                x = width / 2 + (slot - 1) * (step_w + 10) - step_w / 2 if len(order) > 1 else width / 2 - step_w / 2
                top = base_y - heights[i]
                d.rounded_rectangle((x, top, x + step_w, base_y), 10, fill=colours[i] + (255,))
                d.text((x + step_w / 2, top + 22), f"{i + 1}.", font=self.font(30, True), fill=(12, 20, 36), anchor="mm")
                if heights[i] >= 60:
                    d.text((x + step_w / 2, top + 54), f"{steps[i]['total']} pkt", font=self.font(19, True), fill=(12, 20, 36), anchor="mm")
                nick = self.fit(steps[i]["nick"], self.font(21, True), step_w + 6)
                d.text((x + step_w / 2, top - 30 if heights[i] < 60 else top - 16), nick, font=self.font(21, True), fill="white", anchor="mm")
                if heights[i] < 60:   # the low step has no room inside: its points under the name
                    d.text((x + step_w / 2, top - 10), f"{steps[i]['total']} pkt", font=self.font(16, True), fill=YELLOW, anchor="mm")
            d.text((24, h - 22), card["url"], font=self.font(22, True), fill=YELLOW, anchor="lm")
            if card.get("note"):
                d.text((width - 24, h - 22), card["note"], font=self.font(14), fill=(170, 180, 196), anchor="rm")
        elif card["kind"] == "cloud":
            # an MP's word cloud: their name, then the words in centred lines, bigger and brighter
            # the more theirs, the biggest lines in the middle
            d.text((24, 58), card["name"], font=self.font(24, True), fill="white")
            # their 16 most characteristic words of 4 letters or more ("co" and the like say nothing)
            words = sorted((w for w in card["words"] if len(w[0]) >= 4), key=lambda w: -w[1])[:16]
            hi = max((k for _, k in words), default=1) or 1
            styled = [(w, self.font(round(18 + 22 * (k / hi)), k / hi >= 0.45), YELLOW if k / hi >= 0.66 else (240, 242, 248) if k / hi >= 0.2 else (175, 185, 200))
                      for w, k in words]
            left, right, top, bottom = 24, width - 24, 100, h - 40
            lines, line, used = [], [], 0
            for w, f, c in styled:
                wide = f.getlength(w)
                if line and used + 18 + wide > right - left:
                    lines.append(line)
                    line, used = [], 0
                line.append((w, f, c, wide))
                used += (18 if len(line) > 1 else 0) + wide
            if line:
                lines.append(line)
            heights = [max(f.size for _, f, _, _ in ln) + 8 for ln in lines]
            while lines and sum(heights) > bottom - top:   # the smallest lines go first when it is full
                lines.pop()
                heights.pop()
            placed = []   # the lines come biggest first: each next one below, then above, so the biggest is in the middle
            for i, ln in enumerate(lines):
                placed.append(ln) if i % 2 == 0 else placed.insert(0, ln)
            y = top + (bottom - top - sum(heights)) / 2
            for ln in placed:
                lh = max(f.size for _, f, _, _ in ln) + 8
                total = sum(wide for *_, wide in ln) + 18 * (len(ln) - 1)
                x = left + (right - left - total) / 2
                for w, f, c, wide in ln:
                    d.text((x, y + lh / 2), w, font=f, fill=c, anchor="lm")
                    x += wide + 18
                y += lh
            if card.get("note"):
                d.text((24, h - 22), card["note"], font=self.font(13), fill=(150, 160, 178), anchor="lm")
        elif card["kind"] == "mp":
            x0 = 176
            name, f_name = self.name_fit(card["name"], 27, width - x0 - 24, 22)
            d.text((x0, 58), name, font=f_name, fill="white")
            low = f_name.getbbox("gjpyŁ")[3]   # the name's lowest ink
            cy = 58 + low + 12 + 13
            club_chip(d, x0, cy, card["club"], self.font(16, True), self.font(13, True), card.get("now"), card.get("role"), card.get("name"))
            # the constituency on a line of its own under the chip, its number and town whole
            if card.get("district"):
                f_d = self.font(17)
                d.text((x0, cy + 30), self.fit(card["district"], f_d, width - x0 - 24), font=f_d, fill=(205, 212, 225), anchor="lm")
            # small stats along the bottom
            stats = card.get("stats") or []
            sx = x0
            for label, value in stats[:4]:
                d.text((sx, h - 50), value, font=self.font(19, True), fill="white")
                d.text((sx, h - 26), label, font=self.font(13), fill=(170, 180, 196))
                sx += 92
        elif card.get("stats"):
            # a club card: its logo beside the name (drawn with the name, _card), and its
            # figures as four tiles across the card, a large number over its label
            badge = self.logo_badge(card.get("club"), 64)
            if badge:
                im.alpha_composite(badge, (24, 54))
            stats = card["stats"][:4]
            gap, top, bottom = 10, 128, h - 18
            tile = (width - 48 - gap * (len(stats) - 1)) / max(1, len(stats))
            for i, (label, value) in enumerate(stats):
                x = 24 + i * (tile + gap)
                # solid: drawing replaces pixels rather than blending, so a see-through white would
                # punch a hole in the card down to the video; this is the card's colour lightened
                d.rounded_rectangle((x, top, x + tile, bottom), 12, fill=(30, 38, 54, 236))
                size = 34
                while size > 20 and self.font(size, True).getlength(value) > tile - 16:
                    size -= 2
                cx = x + tile / 2
                d.text((cx, top + (bottom - top) * 0.42), value, font=self.font(size, True), fill="white", anchor="mm")
                d.text((cx, top + (bottom - top) * 0.78), label.upper(), font=self.font(13, True), fill=(170, 180, 196), anchor="mm")
        else:
            for i, line in enumerate(textwrap.wrap(card.get("text") or "", 52)[:3]):
                d.text((24, h - 84 + i * 24), line, font=self.font(17), fill=(205, 212, 225))
        self._cards[key] = (card, im)
        return im

    # ---- Top 5 cards: five MPs, the rows coming in one after another
    def top5_rows(self, card):
        """A Top 5's rows, or a region card's (no ranking there: a dot in the club's colour)."""
        ranked = card.get("kind") != "region"
        key = ("rows", id(card))
        if key in self._cards:
            return self._cards[key]
        rows = []
        medals = [(240, 196, 64), (196, 204, 214), (205, 127, 50)]
        for i, r in enumerate(card["rows"]):
            im = Image.new("RGBA", (528, 50), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((0, 0, 527, 49), 10, fill=(255, 255, 255, 18 if i % 2 else 30))
            if ranked:
                badge = medals[i] if i < 3 else (90, 104, 128)
                d.ellipse((8, 9, 40, 41), fill=badge + (255,))
                d.text((24, 25), str(i + 1), font=self.font(18, True), fill=(12, 20, 36) if i < 3 else "white", anchor="mm")
            else:
                d.ellipse((14, 15, 34, 35), fill=club_colour(r["club"]) + (255,))
            photo = self.photo(r["mp"])
            if photo:
                pw, ph = 34, 42
                scale = max(pw / photo.width, ph / photo.height)
                p = photo.resize((max(1, round(photo.width * scale)), max(1, round(photo.height * scale))), Image.LANCZOS)
                p = p.crop(((p.width - pw) // 2, 0, (p.width - pw) // 2 + pw, ph))
                mask = Image.new("L", (pw, ph), 0)
                ImageDraw.Draw(mask).rounded_rectangle((0, 0, pw - 1, ph - 1), 7, fill=255)
                im.paste(p, (50, 4), mask)
            # the name, up to the number on the right
            # the name, then its club's pill on the same line, both up to the number on the right
            f_club = self.font(13, True)
            club_txt = club_short(r["club"], r["name"]) if r["club"].startswith("niez") else r["club"]
            club_w = f_club.getlength(club_txt) + 2 * round(21 * 0.38) + 12
            name, f_name = self.name_fit(r["name"], 19, 514 - 96 - 16 - club_w - self.font(24, True).getlength(r["value"]), 15)
            cap = f_name.getbbox("H")
            d.text((96, 25 + (cap[3] - cap[1]) / 2), name, font=f_name, fill="white", anchor="ls")
            pill(d, 96 + f_name.getlength(name) + 12, 25, club_txt, f_club, club_colour(r["club"]) + (255,), h=21)
            d.text((514, 25), r["value"], font=self.font(24, True), fill=YELLOW, anchor="rm")
            rows.append(im)
        self._cards[key] = rows
        return rows

    def region(self, card, t, length):
        """Posłowie z regionu: a Top 5's look, its MPs five at a time, the pages in turn (the
        card slides in and out once; each page's rows come in as a Top 5's do)."""
        pages = [card["rows"][i:i + 5] for i in range(0, len(card["rows"]), 5)] or [[]]
        per = length / len(pages)
        page = min(len(pages) - 1, int(t // per))
        key = ("region-page", id(card), page)
        if key not in self._cards:
            self._cards[key] = {**card, "rows": pages[page], "_page": f"{page + 1}/{len(pages)}" if len(pages) > 1 else ""}
        return self.top5(self._cards[key], t, length, rows_t=t - page * per if page else t)

    def top5(self, card, t, length, rows_t=None):
        key = ("top5", id(card))
        if key not in self._cards:
            width, h = 560, 44 + 12 + max(len(card["rows"]), 5 if card.get("kind") == "region" else 0) * 54 + 8   # a small club's has fewer rows
            im = Image.new("RGBA", (width, h), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((0, 0, width - 1, h - 1), 16, fill=NAVY + (245,))
            colour = club_colour(card["for_club"]) if card.get("for_club") else ACCENT
            self.card_head(d, width, h, card["title"], colour, right_room=110)
            badge = self.logo_badge(card.get("for_club"), 36) if card.get("for_club") else None
            if badge:
                im.alpha_composite(badge, (width - 50, 4))
            elif card.get("kind") == "region":
                d.text((width - 24, 22), card.get("_page") or "", font=self.font(17, True), fill=YELLOW, anchor="rm")
            else:   # a bottom five says so: it is no Top 5
                d.text((width - 50, 12), "MIN" if card.get("bottom") else "TOP", font=self.font(18, True), fill=YELLOW)
            self._cards[key] = im
        base = self._cards[key].copy()
        # each row slides in from the right, one after another
        rt = t if rows_t is None else rows_t
        for i, row in enumerate(self.top5_rows(card)):
            k = clamp((rt - 0.5 - i * 0.18) / 0.35)
            if k <= 0:
                continue
            x = 16 + round((1 - ease_out_back(k)) * 300)
            piece = row.copy()
            if k < 1:
                piece.putalpha(piece.getchannel("A").point(lambda a, k=k: round(a * min(1, k * 1.6))))
            base.alpha_composite(piece.crop((0, 0, min(piece.width, base.width - x), piece.height)), (x, 56 + i * 54))
        return self._place(base, t, length)

    def _place(self, base, t, length):
        """Shrunk, in the bottom right corner, beside the caption box, sliding in and out
        (while it slides, shrunk the cheap way: it moves too fast for the difference to show)."""
        moving = t < 0.6 or t > length - 0.5
        base = base.resize((round(base.width * CARD_SCALE), round(base.height * CARD_SCALE)),
                           Image.BILINEAR if moving else Image.LANCZOS)
        width, h = base.size
        x_end, y = W - width - 20, H - h - 18
        if t < 0.6:
            x = W + 10 - (W + 10 - x_end) * ease_out_back(clamp(t / 0.6))
        elif t > length - 0.5:
            x = x_end + (W + 10 - x_end) * ease_in(clamp((t - (length - 0.5)) / 0.5))
        else:
            x = x_end
        return base, round(x), y

    def card(self, card, t, length):
        """The card at time t (seconds) of its turn on screen: (image, x, y), or None.
        Between its entrance (number counted, photo in, shine gone, rows in: STILL s)
        and its exit a card does not move, so that part is drawn once."""
        # still between its entrance and its exit, except a card in pages (Posłowie z regionu)
        still = STILL <= t <= length - 0.6 and card.get("kind") != "region"
        key = (id(card), length)
        hit = self._stills.get(key)
        if still and hit and hit[0] is card:   # the very card, not one that came to have its id
            return hit[1]
        out = self._card(card, t, length)
        if still:
            if len(self._stills) > 20:
                self._stills.clear()
            self._stills[key] = (card, out)
        return out

    def _card(self, card, t, length):
        if card.get("kind") == "region":
            return self.region(card, t, length)
        if card.get("kind") == "top5":
            return self.top5(card, t, length)
        base = self.card_base(card).copy()
        d = ImageDraw.Draw(base)
        width, h = base.size
        if card["kind"] in ("promo", "cloud", "podium", "ai", "path", "seat"):
            return self._shine(base, t, length)
        # the number counts up (numbers only; "99,1%" or "261:172" are shown as they are)
        value = card["value"]
        shown = str(value)
        if isinstance(value, int):
            k = clamp((t - 0.35) / 1.1)
            shown = str(round(value * (1 - (1 - k) ** 3)))
        mp = card["kind"] == "mp"
        nx, ny = (176, 156 if card.get("district") else 128) if mp else (24, 56)
        if card.get("stats") and not mp and self.club_logo(card.get("club")):
            nx, ny = 102, 58   # right of the club's logo
        # a club card's name, above its tiles, is a heading rather than a figure
        size = 58 if mp else 44 if card.get("stats") else 66
        # the unit sits right of the value, in at most two lines measured in pixels (a
        # count of characters let "Klub Parlamentarny Centrum" run off the card); a long
        # value (a club's name) is set smaller until the unit fits whole
        unit, f_unit = card.get("unit") or "", self.font(18)

        def unit_lines(size):
            room = width - 24 - (nx + self.font(size, True).getlength(shown) + 14)
            lines = self.wrap(unit, f_unit, room) if unit and room > 0 else []
            whole = room >= 90 and not (lines and lines[-1].endswith("…") and not unit.endswith("…"))
            return lines, whole

        lines, whole = unit_lines(size)
        while size > 30 and (not whole or self.font(size, True).getlength(shown) > width - nx - 24):
            size -= 4
            lines, whole = unit_lines(size)
        d.text((nx, ny), shown, font=self.font(size, True), fill=YELLOW)
        nb = d.textbbox((nx, ny), shown, font=self.font(size, True))
        for i, line in enumerate(lines):
            d.text((nb[2] + 14, ny + 14 + i * 22), line, font=f_unit, fill=(205, 212, 225))
        # the photo pops in with a little overshoot
        if mp:
            photo = self.photo(card["mp"])
            if photo:
                s = 0.6 + 0.4 * ease_out_back(clamp((t - 0.25) / 0.45), 2.4) if t < 0.7 else 1.0
                pw, ph = max(1, round(132 * s)), max(1, round(166 * s))
                # the photo at the card's size once (LANCZOS from the full photo took the most
                # of a frame, every frame of the entrance); the pop-in scales from that
                full = self.card_photo(card["mp"], photo)
                p = full if (pw, ph) == full.size else full.resize((pw, ph), Image.BILINEAR)
                mask = Image.new("L", (pw, ph), 0)
                ImageDraw.Draw(mask).rounded_rectangle((0, 0, pw - 1, ph - 1), 12, fill=255)
                cx, cy = 22 + 66, 58 + 83
                base.paste(p, (cx - pw // 2, cy - ph // 2), mask)
        return self._shine(base, t, length)

    def _shine(self, base, t, length):
        """A shine sweeps across once, then the card is placed."""
        width, h = base.size
        k = (t - 0.9) / 0.6
        if 0 <= k <= 1:
            shine = Image.new("RGBA", base.size, (0, 0, 0, 0))
            sd = ImageDraw.Draw(shine)
            x = -120 + k * (width + 240)
            sd.polygon([(x, 0), (x + 50, 0), (x - 30, h), (x - 80, h)], fill=(255, 255, 255, 46))
            alpha = base.getchannel("A")
            shine.putalpha(Image.composite(shine.getchannel("A"), Image.new("L", base.size, 0), alpha))
            base.alpha_composite(shine)
        return self._place(base, t, length)

    # ---- a break in the sitting: a comparison over the hall, as a football line-up
    def compare_base(self, card):
        """The still part of a comparison: the panel, both sides, labels and headline (rows apart)."""
        key = ("compare", id(card))
        if key in self._cards:
            return self._cards[key]
        x0, y0, x1, y1 = CMP_BOX
        pw, ph = x1 - x0, y1 - y0
        im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        bg = (12, 20, 36)
        d.rounded_rectangle((0, 0, pw - 1, ph - 1), 24, fill=bg + (236,))
        cx, head = pw // 2, 172
        a, b = card["sides"]
        # the two halves of the header in the sides' colours, fading towards the middle
        for side_, sign in ((a, -1), (b, 1)):
            colour = club_colour(side_["club"])
            for i in range(cx - 40):
                k = 1 - i / (cx - 40)
                c = mix(bg, colour, 0.85 * k ** 0.8)
                x = cx - 40 - i if sign < 0 else cx + 40 + i
                d.line((x, 0, x, head), fill=c + (236,))
        d.rectangle((0, head, pw, head + 3), fill=(255, 212, 121, 255))
        for side_, sign in ((a, -1), (b, 1)):
            outer = 36 if sign < 0 else pw - 36
            anchor = "la" if sign < 0 else "ra"
            # the face or the logo, at the outer edge
            pic = None
            if side_.get("mp"):
                face = self.photo(side_["mp"])
                if face:
                    fw, fh = 104, 130
                    sc = max(fw / face.width, fh / face.height)
                    f = face.resize((max(1, round(face.width * sc)), max(1, round(face.height * sc))), Image.LANCZOS)
                    f = f.crop(((f.width - fw) // 2, 0, (f.width - fw) // 2 + fw, fh)).convert("RGBA")
                    mask = Image.new("L", (fw, fh), 0)
                    ImageDraw.Draw(mask).rounded_rectangle((0, 0, fw - 1, fh - 1), 14, fill=255)
                    pic = Image.new("RGBA", (fw, fh), (0, 0, 0, 0))
                    pic.paste(f, (0, 0), mask)
            else:
                pic = self.logo_badge(side_["club"], 112)
            px = outer if sign < 0 else outer - (pic.width if pic else 0)
            if pic:
                im.alpha_composite(pic, (px, (head - pic.height) // 2 + 4))
            tx = (outer + (pic.width + 22 if pic else 0)) if sign < 0 else (outer - (pic.width + 22 if pic else 0))
            name, f_name = self.name_fit(side_["name"], 40, cx - 120 - (pic.width if pic else 0), 26)
            d.text((tx, 34), name, font=f_name, fill="white", anchor=anchor)
            chip = f"{side_['club']} · {side_['tag'].upper()}" if side_.get("mp") else side_["tag"].upper()
            f_chip = self.font(15, True)
            wdt = f_chip.getlength(chip) + 2 * round(26 * 0.38)
            pill(d, tx if sign < 0 else tx - wdt, 104, chip, f_chip, club_colour(side_["club"]) + (255,), h=26)
            d.text((tx, 128), side_.get("sub") or "", font=self.font(17), fill=(205, 212, 225), anchor=anchor)
        # VS in a ring in the middle
        d.ellipse((cx - 40, head // 2 - 40, cx + 40, head // 2 + 40), fill=bg + (255,), outline=(255, 212, 121, 255), width=3)
        d.text((cx, head // 2), "VS", font=self.font(32, True), fill=(255, 212, 121), anchor="mm")
        for i, row in enumerate(card["rows"]):
            y = CMP_ROWS + i * CMP_STEP
            d.text((cx, y), row["label"].upper(), font=self.font(14, True), fill=(170, 180, 196), anchor="mm")
        d.text((cx, ph - 74), card.get("headline") or "", font=self.font(26, True), fill="white", anchor="mm")
        d.text((cx, ph - 40), card.get("sub") or "", font=self.font(15), fill=(170, 180, 196), anchor="mm")
        self._cards[key] = im
        return im

    def compare(self, card, t, length):
        """The comparison at time t of its turn: (image, x, y). The panel rises in, the rows
        come in one after another from the middle, and it all fades at the end; in between it
        does not move, so that part is drawn once."""
        still = 2.4 <= t <= length - 0.6
        key = ("compare-still", id(card))
        hit = self._stills.get(key)
        if still and hit and hit[0] is card:
            return hit[1]
        out = self._compare(card, t, length)
        if still:
            self._stills[key] = (card, out)
        return out

    def _compare(self, card, t, length):
        base = self.compare_base(card).copy()
        d = ImageDraw.Draw(base)
        pw = base.width
        cx, half = pw // 2, 330
        bg = (12, 20, 36)
        a, b = card["sides"]
        ca, cb = club_colour(a["club"]), club_colour(b["club"])
        if ca == cb or sum(abs(p - q) for p, q in zip(ca, cb)) < 60:
            cb = mix(cb, (255, 255, 255), 0.45)   # two sides of one colour: the right one lighter
        for i, row in enumerate(card["rows"]):
            k = ease_out_back(clamp((t - 0.45 - i * 0.12) / 0.5), 1.2)
            if k <= 0:
                continue
            y = CMP_ROWS + i * CMP_STEP + 22
            va, vb = row["a"], row["b"]
            tot = (va + vb) or 1
            la, lb = max(4, round(half * va / tot * min(1, k))), max(4, round(half * vb / tot * min(1, k)))
            # "none" (breaks of the club line): more is neither better nor worse, so no side is lit
            better = row["better"]
            win_a = better != "none" and (va > vb if better == "more" else va < vb)
            win_b = better != "none" and (vb > va if better == "more" else vb < va)
            even = 0.7 if better == "none" else 0.45
            d.rounded_rectangle((cx - 10 - la, y - 7, cx - 10, y + 7), 6, fill=(ca if win_a else mix(bg, ca, even)) + (255,))
            d.rounded_rectangle((cx + 10, y - 7, cx + 10 + lb, y + 7), 6, fill=(cb if win_b else mix(bg, cb, even)) + (255,))
            fa, fb = self.font(30, True), self.font(30, True)
            d.text((cx - half - 34, y), row["show"][0], font=fa, fill=YELLOW if win_a else (236, 238, 245), anchor="rm")
            d.text((cx + half + 34, y), row["show"][1], font=fb, fill=YELLOW if win_b else (236, 238, 245), anchor="lm")
        # in: rising and fading in; out: fading
        x0, y0, _, _ = CMP_BOX
        if t < 0.5:
            k = ease_out_back(clamp(t / 0.5), 1.0)
            y0 += round((1 - k) * 40)
            base.putalpha(base.getchannel("A").point(lambda v, k=clamp(t / 0.35): round(v * k)))
        elif t > length - 0.6:
            k = clamp((length - t) / 0.6)
            base.putalpha(base.getchannel("A").point(lambda v, k=k: round(v * k)))
        return base, x0, y0

    def list_scene(self, title, subtitle, rows, t, length, rows_t=None):
        """A list over the hall in a break (the agenda, today's votes): a heading strip and up to
        nine rows of (number, text, badge, state); state "done" is dimmed, "next" lit, "adopted" /
        "rejected" colour the badge. Rows come in one after another; it fades at the end."""
        x0, y0, x1, y1 = CMP_BOX
        pw, ph = x1 - x0, y1 - y0
        key = ("list", title, subtitle, tuple(tuple(r) for r in rows))
        if key not in self._cards:
            lists = [k for k in self._cards if isinstance(k, tuple) and k[0] in ("list", "list-still")]
            if len(lists) > 8:   # the agenda and the votes change as the day goes: drop the old ones
                for k in lists:
                    del self._cards[k]
            im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            bg = NAVY
            d.rounded_rectangle((0, 0, pw - 1, ph - 1), 24, fill=bg + (245,))
            self.scene_edge(d, pw, ph)
            # the title on the left, what it counts on the right; a title too long for both gets a
            # smaller size, then the subtitle goes under it ("Sejmowa liga: najlepsi na 68. posiedzeniu")
            fs, room = self.vfont(17), pw - 72
            sub_w = fs.getlength(subtitle)
            size = next((z for z in (36, 32, 28) if self.vfont(z, "SemiBold").getlength(title) + sub_w + 32 <= room), None)
            if size:
                d.text((36, 50), title, font=self.vfont(size, "SemiBold"), fill="white", anchor="lm")
                d.text((pw - 36, 50), subtitle, font=fs, fill=MUTED_TXT, anchor="rm")
            else:
                d.text((36, 36), self.fit(title, self.vfont(30, "SemiBold"), room), font=self.vfont(30, "SemiBold"), fill="white", anchor="lm")
                d.text((36, 74), subtitle, font=fs, fill=MUTED_TXT, anchor="lm")
            rows_im = []
            for number, text, badge, state in rows[:9]:
                r = Image.new("RGBA", (pw - 48, 50), (0, 0, 0, 0))
                rd = ImageDraw.Draw(r)
                lit = state == "next"
                rd.rounded_rectangle((0, 0, r.width - 1, 49), 12, fill=(mix(bg, ACCENT, 0.55) if lit else mix(bg, (255, 255, 255), 0.06)) + (255,))
                dim = state == "done"
                rd.text((18, 25), number, font=self.vfont(19, "SemiBold"), fill=(110, 122, 142) if dim else TIMER_BLUE, anchor="lm")
                f = self.vfont(19, "SemiBold" if lit else "Regular")
                room = r.width - 110 - (f.getlength(badge) + 40 if badge else 0)
                rd.text((96, 25), self.fit(text, f, room), font=f, fill=(150, 160, 178) if dim else (240, 242, 248), anchor="lm")
                if badge:
                    fb = self.vfont(14, "SemiBold")
                    bw = fb.getlength(badge)
                    colour = {"adopted": (40, 150, 90), "rejected": (190, 60, 60), "next": (255, 212, 121), "done": (70, 80, 98)}.get(state, (70, 80, 98))
                    bx = r.width - 18 - bw
                    rd.rounded_rectangle((bx - 10, 12, r.width - 8, 38), 9, fill=colour + (255,))
                    rd.text((bx, 25), badge, font=fb, fill=(12, 20, 36) if state == "next" else "white", anchor="lm")
                rows_im.append(r)
            self._cards[key] = (im, rows_im)
        im, rows_im = self._cards[key]
        rt0 = t if rows_t is None else rows_t
        settled = rt0 > 0.4 + len(rows_im) * 0.08 + 0.4 and 0.5 <= t <= length - 0.6
        skey = ("list-still", key)
        if settled and skey in self._cards:
            return self._cards[skey]
        base = im.copy()
        rt = t if rows_t is None else rows_t   # a new page: its rows come in again
        for i, r in enumerate(rows_im):
            k = clamp((rt - 0.4 - i * 0.08) / 0.35)
            if k <= 0:
                continue
            piece = r.copy()
            if k < 1:
                piece.putalpha(piece.getchannel("A").point(lambda a, k=k: round(a * k)))
            base.alpha_composite(piece, (24 + round((1 - ease_out_back(k)) * 60), 118 + i * 56))
        if t < 0.5:
            y0 += round((1 - ease_out_back(clamp(t / 0.5), 1.0)) * 40)
            base.putalpha(base.getchannel("A").point(lambda v, k=clamp(t / 0.35): round(v * k)))
        elif t > length - 0.6:
            base.putalpha(base.getchannel("A").point(lambda v, k=clamp((length - t) / 0.6): round(v * k)))
        if settled:
            self._cards[skey] = (base, x0, y0)
        return base, x0, y0

    # where each position sits in the fantasy game's hall, as on the site (static/league.js SEATS):
    # (distance from the rostrum, 0-1; angle, degrees)
    LEAGUE_SEATS = {0: [(0.28, 135), (0.28, 45)], 2: [(0.62, 150), (0.62, 115)], 3: [(0.62, 65), (0.62, 30)],
                    1: [(1, 122), (1, 58)], 4: [(1, 166)], 5: [(1, 14)]}

    def league_hall(self, key, title, subtitle, seats, t, length):
        """A squad of the fantasy game in the hall, as the site draws it: the benches, each MP at
        their position's place with their photo, surname, points and position, the captain in
        gold. seats: [{"mp", "name", "pos" (index), "label", "points", "captain"}]."""
        x0, y0, x1, y1 = CMP_BOX
        pw, ph = x1 - x0, y1 - y0
        ck = ("league", key)
        if ck not in self._cards:
            for k in [k for k in self._cards if isinstance(k, tuple) and k[0] == "league"]:
                del self._cards[k]   # one leader at a time
            im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            hall_top = 100
            d.rounded_rectangle((0, 0, pw - 1, ph - 1), 24, fill=(18, 34, 61, 240))
            self.scene_edge(d, pw, ph)
            d.text((36, 50), title, font=self.vfont(36, "SemiBold"), fill="white", anchor="lm")
            d.text((pw - 36, 50), subtitle, font=self.vfont(17), fill=MUTED_TXT, anchor="rm")
            # the benches: rows of dots in arcs round the rostrum
            cx, cy = pw / 2, ph - 34
            rx, ry = pw * 0.44, (ph - hall_top - 20) * 0.92
            for r in (0.2, 0.32, 0.44, 0.56, 0.68, 0.8, 0.92, 1.04):
                n = round(14 + r * 46)
                for j in range(n + 1):
                    a = math.pi * (0.02 + 0.96 * j / n)
                    x, y = cx + math.cos(a) * r * rx, cy - math.sin(a) * r * ry
                    if y > hall_top + 6:
                        d.rounded_rectangle((x - 5, y - 4, x + 5, y + 4), 2, fill=(58, 91, 140, 150))
            d.rounded_rectangle((cx - 60, ph - 30, cx + 60, ph - 8), 6, fill=(224, 183, 90, 255))
            d.text((cx, ph - 19), "MÓWNICA", font=self.font(13, True), fill=(18, 34, 61), anchor="mm")
            used = {}
            for sdata in seats:
                k = used[sdata["pos"]] = used.get(sdata["pos"], -1) + 1
                r, a = (self.LEAGUE_SEATS.get(sdata["pos"]) or [(0.9, 90)] * 2)[min(k, 1)]
                sx = cx + math.cos(math.radians(a)) * r * rx
                sy = cy - math.sin(math.radians(a)) * r * ry
                bw, bh = 132, 128
                bx, by = sx - bw / 2, min(max(sy - bh / 2, hall_top + 6), ph - bh - 36)
                gold = sdata.get("captain")
                d.rounded_rectangle((bx, by, bx + bw, by + bh), 12, fill=(247, 248, 251, 255),
                                    outline=(224, 183, 90, 255) if gold else None, width=4 if gold else 0)
                photo = self.photo(sdata["mp"])
                if photo:
                    side = min(photo.width, photo.height)
                    p = photo.crop(((photo.width - side) // 2, 0, (photo.width - side) // 2 + side, side)).resize((52, 52), Image.LANCZOS)
                    mask = Image.new("L", (52, 52), 0)
                    ImageDraw.Draw(mask).ellipse((0, 0, 51, 51), fill=255)
                    im.paste(p, (round(sx - 26), round(by + 8)), mask)
                else:
                    d.ellipse((sx - 26, by + 8, sx + 26, by + 60), fill=(223, 227, 234))
                surname = sdata["name"].split()[-1]
                d.text((sx, by + 72), self.fit(surname, self.font(16, True), bw - 10), font=self.font(16, True), fill=(18, 34, 61), anchor="mm")
                d.text((sx, by + 92), f"{sdata['points']} pkt", font=self.font(15, True), fill=ACCENT, anchor="mm")
                lab = sdata["label"].upper()
                fl = self.font(11, True)
                lw = fl.getlength(lab)
                d.rounded_rectangle((sx - lw / 2 - 7, by + 104, sx + lw / 2 + 7, by + 120), 8, fill=(231, 239, 251))
                d.text((sx, by + 112), lab, font=fl, fill=ACCENT, anchor="mm")
                if gold:
                    d.ellipse((bx + bw - 22, by - 8, bx + bw + 6, by + 20), fill=(224, 183, 90), outline=(18, 34, 61), width=2)
                    d.text((bx + bw - 8, by + 6), "C", font=self.font(14, True), fill=(18, 34, 61), anchor="mm")
            self._cards[ck] = im
        im = self._cards[ck]
        if t < 0.5:
            base = im.copy()
            base.putalpha(base.getchannel("A").point(lambda v, k=clamp(t / 0.35): round(v * k)))
            return base, x0, y0 + round((1 - ease_out_back(clamp(t / 0.5), 1.0)) * 40)
        if t > length - 0.6:
            base = im.copy()
            base.putalpha(base.getchannel("A").point(lambda v, k=clamp((length - t) / 0.6): round(v * k)))
            return base, x0, y0
        return im, x0, y0

    def hall_scene(self, key, title, subtitle, seats, order, legend, t, length, badge=None, area=None, side=None, note=None):
        """The Sejm's chamber over the hall in a break: every seat (seats: [(x, y, colour)], x and
        y from 0 to 1 as on the Chancellery's plan, colour None for an empty seat), lit one after
        another in `order` (seat indices) over the scene's first seconds, and under it a legend
        whose figures rise with them: legend(p) -> [(colour, label)] for p from 0 to 1. A frame
        draws only the seats new since the last (the panel kept between frames), and once all
        are in the same frame stands still. area: where in the panel the seats go (x0, y0, x1, y1);
        side(draw, t) draws more on each frame (the clubs beside a vote) and returns True once it
        stands still."""
        x0, y0, x1, y1 = CMP_BOX
        pw, ph = x1 - x0, y1 - y0
        GROW = 2.6   # seconds for all the seats to come in
        p = clamp((t - 0.5) / GROW)
        n = round(p * len(order))
        st = self._cards.get(("hall", key))
        if st is None:
            for k in [k for k in self._cards if isinstance(k, tuple) and k[0] in ("hall", "hall-still")]:
                del self._cards[k]
            im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            bg = NAVY
            d.rounded_rectangle((0, 0, pw - 1, ph - 1), 24, fill=bg + (245,))
            self.scene_edge(d, pw, ph)
            d.text((36, 34), title, font=self.vfont(34, "SemiBold"), fill="white", anchor="lm")
            nw = round(self.font(18, True).getlength(note)) + 24 if note else 0
            d.text((36, 76), self.fit(subtitle, self.vfont(17), pw - 72 - max(nw, 240 if badge else 0)), font=self.vfont(17),
                   fill=MUTED_TXT, anchor="lm")
            if note:   # what the result means, where it reads the other way round (a motion to reject)
                d.text((pw - 36, 78), note, font=self.font(18, True), fill=YELLOW, anchor="rm")
            if badge:
                text, colour = badge
                fb = self.font(20, True)
                bw = fb.getlength(text)
                by = 14 if note else 32   # above the note, when there is one
                d.rounded_rectangle((pw - 36 - bw - 24, by, pw - 36, by + 36), 12, fill=colour + (255,))
                d.text((pw - 36 - bw - 12, by + 18), text, font=fb, fill="white", anchor="lm")
            # the seats' places: the plan fitted into the panel under the heading, above the legend
            xs, ys = [q[0] for q in seats], [q[1] for q in seats]
            ax0, ay0, ax1, ay1 = area or (40, 118, pw - 40, ph - 70)
            sx = (ax1 - ax0) / (max(xs) - min(xs))
            sy = (ay1 - ay0) / (max(ys) - min(ys))
            k = min(sx, sy * 1.0)
            ox = ax0 + ((ax1 - ax0) - (max(xs) - min(xs)) * k) / 2
            oy = ay0 + ((ay1 - ay0) - (max(ys) - min(ys)) * k) / 2
            size = max(6, round(k * 0.0095))
            boxes = [(round(ox + (x - min(xs)) * k), round(oy + (y - min(ys)) * k)) for x, y, _ in seats]
            for (bx, by), (_, _, c) in zip(boxes, seats):   # the empty plan, faint
                d.rounded_rectangle((bx - size // 2, by - size // 2, bx + size // 2, by + size // 2), 2, fill=(36, 48, 70, 255))
            st = {"im": im, "drawn": 0, "boxes": boxes, "size": size}
            self._cards[("hall", key)] = st
        if n >= len(order) and ("hall-still", key) in self._cards and 0.5 <= t <= length - 0.6:
            return self._cards[("hall-still", key)]
        d = ImageDraw.Draw(st["im"])
        half = st["size"] // 2
        for i in order[st["drawn"]:n]:   # only the seats new since the last frame
            c = seats[i][2]
            if c is None:
                continue
            bx, by = st["boxes"][i]
            d.rounded_rectangle((bx - half, by - half, bx + half, by + half), 2, fill=c + (255,))
        st["drawn"] = max(st["drawn"], n)
        base = st["im"].copy()
        bd = ImageDraw.Draw(base)
        # the legend, its figures rising with the seats; smaller type and gaps when every club is listed and
        # it would not fit (measured with the final figures, so it does not shrink as they rise)
        items, final = legend(p), legend(1)
        size, gap = 19, 28
        while size > 14 and 40 + sum(24 + self.font(size, True).getlength(lab) + gap for _, lab in final) > pw - 30:
            size -= 1
            gap = max(16, gap - 3)
        f = self.font(size, True)
        x = 40
        for colour, label in items:
            bd.rounded_rectangle((x, ph - 46, x + 16, ph - 30), 4, fill=colour + (255,))
            bd.text((x + 24, ph - 38), label, font=f, fill=(236, 238, 245), anchor="lm")
            x += 24 + round(f.getlength(label)) + gap
        done = side(bd, t) if side else True
        if t < 0.5:
            y0 += round((1 - ease_out_back(clamp(t / 0.5), 1.0)) * 40)
            base.putalpha(base.getchannel("A").point(lambda v, k=clamp(t / 0.35): round(v * k)))
        elif t > length - 0.6:
            base.putalpha(base.getchannel("A").point(lambda v, k=clamp((length - t) / 0.6): round(v * k)))
        elif n >= len(order) and done:
            self._cards[("hall-still", key)] = (base, x0, y0)
        return base, x0, y0

    def text_scene(self, key, title, subtitle, rows, t, length, badge=None, fade=(True, True)):
        """Lines of text over the hall, large (what an amendment changes, full screen): rows of
        (colour, line), "w" white, "r" removed, "g" added, "y" gold (who proposed it). fade: (in, out), so pages in a row do not
        each fade."""
        x0, y0, x1, y1 = CMP_BOX
        pw, ph = x1 - x0, y1 - y0
        ck = ("text", key, title, subtitle, tuple(rows), badge)
        im = self._cards.get(ck)
        if im is None:
            for k in [k for k in self._cards if isinstance(k, tuple) and k[0] == "text"]:
                del self._cards[k]
            im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            bg = NAVY
            d.rounded_rectangle((0, 0, pw - 1, ph - 1), 24, fill=bg + (245,))
            self.scene_edge(d, pw, ph)
            d.text((36, 34), self.fit(title, self.vfont(34, "SemiBold"), pw - 72 - (240 if badge else 0)),
                   font=self.vfont(34, "SemiBold"), fill="white", anchor="lm")
            d.text((36, 76), self.fit(subtitle, self.vfont(17), pw - 72), font=self.vfont(17), fill=MUTED_TXT, anchor="lm")
            if badge:
                text, colour = badge
                fb = self.font(20, True)
                bw = fb.getlength(text)
                d.rounded_rectangle((pw - 36 - bw - 24, 32, pw - 36, 68), 12, fill=colour + (255,))
                d.text((pw - 36 - bw - 12, 50), text, font=fb, fill="white", anchor="lm")
            colours = {"w": (235, 238, 245), "r": RED, "g": GREEN, "y": (255, 212, 121)}
            f = self.font(TEXT_SIZE)
            for i, (c, line) in enumerate(rows):
                if c in "rg":   # a faint band behind removed and added lines, as on the site
                    d.rectangle((24, 124 + i * TEXT_STEP - 4, pw - 24, 124 + (i + 1) * TEXT_STEP - 6),
                                fill=mix(bg, (200, 60, 60) if c == "r" else (50, 160, 80), 0.22) + (255,))
                d.text((36, 124 + i * TEXT_STEP), line, font=f, fill=colours[c])
            self._cards[ck] = im
        if fade[0] and t < 0.4:
            base = im.copy()
            base.putalpha(base.getchannel("A").point(lambda v, k=clamp(t / 0.35): round(v * k)))
            return base, x0, y0 + round((1 - ease_out_back(clamp(t / 0.4), 1.0)) * 30)
        if fade[1] and t > length - 0.6:
            base = im.copy()
            base.putalpha(base.getchannel("A").point(lambda v, k=clamp((length - t) / 0.6): round(v * k)))
            return base, x0, y0
        return im, x0, y0

    def mini_vote(self, key, title, subtitle, seats, totals, badge, note=None):
        """A vote's result in a small window (MINI_BOX): its number and result, the chamber seat by
        seat, the four totals. seats as for hall_scene; totals [(colour, label)]."""
        ck = ("mini", key)
        im = self._cards.get(ck)
        if im is not None:
            return im
        for k in [k for k in self._cards if isinstance(k, tuple) and k[0] == "mini"]:
            del self._cards[k]
        im = Image.new("RGBA", (MINI_W, MINI_H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        # the cards' style (scene_edge): navy, an edge on the left, a solid line under the heading
        d.rounded_rectangle((0, 0, MINI_W - 1, MINI_H - 1), 16, fill=NAVY + (245,))
        d.rounded_rectangle((0, 0, 8, MINI_H - 1), 4, fill=ACCENT + (255,))
        d.rectangle((16, 52, MINI_W - 16, 53), fill=SCENE_RULE + (255,))
        text, colour = badge
        fb = self.vfont(13, "Bold")
        bw = fb.getlength(text)
        d.rounded_rectangle((MINI_W - 14 - bw - 16, 10, MINI_W - 14, 34), 8, fill=colour + (255,))
        d.text((MINI_W - 14 - bw - 8, 22), text, font=fb, fill="white", anchor="lm")
        ft = self.vfont(18, "SemiBold")
        d.text((20, 21), self.fit(title, ft, MINI_W - 50 - bw), font=ft, fill="white", anchor="lm")
        fs = self.vfont(13, "SemiBold" if note else "Regular")
        d.text((20, 42), self.fit(note or subtitle, fs, MINI_W - 36), font=fs, fill=YELLOW if note else MUTED_TXT, anchor="lm")
        xs, ys = [q[0] for q in seats], [q[1] for q in seats]
        ax0, ay0, ax1, ay1 = 20, 62, MINI_W - 20, MINI_H - 52
        k = min((ax1 - ax0) / (max(xs) - min(xs)), (ay1 - ay0) / (max(ys) - min(ys)))
        ox = ax0 + ((ax1 - ax0) - (max(xs) - min(xs)) * k) / 2
        oy = ay0 + ((ay1 - ay0) - (max(ys) - min(ys)) * k) / 2
        for x, y, c in seats:
            bx, by = round(ox + (x - min(xs)) * k), round(oy + (y - min(ys)) * k)
            d.rectangle((bx - 1, by - 1, bx + 2, by + 2), fill=(c or (36, 48, 70)) + (255,))
        f = self.vfont(14, "SemiBold")
        for i, (c, label) in enumerate(totals):   # two by two
            x, y = 18 + (i % 2) * 168, MINI_H - 42 + (i // 2) * 20
            d.rounded_rectangle((x, y - 5, x + 10, y + 5), 3, fill=c + (255,))
            d.text((x + 16, y), label, font=f, fill=(236, 238, 245), anchor="lm")
        self._cards[ck] = im
        return im

    def banner(self, frame, text):
        """`frame` (RGBA bytes) with a notice across the top, in the accent: a restart coming."""
        im = Image.frombytes("RGBA", (W, H), frame) if isinstance(frame, (bytes, bytearray)) else frame.copy()
        b = self._cards.get(("banner", text))
        if b is None:
            f = self.font(22, True)
            b = Image.new("RGBA", (W, 64), (0, 0, 0, 0))
            d = ImageDraw.Draw(b)
            d.rounded_rectangle((24, 8, W - 24, 56), 16, fill=(255, 212, 121, 245))
            d.text((W // 2, 32), text, font=f, fill=(12, 20, 36), anchor="mm")
            self._cards[("banner", text)] = b
        im.alpha_composite(b, (0, 12))
        return im.tobytes()

    def frame_scene(self, scene, clock=None, label="PRZERWA W OBRADACH"):
        """A frame of a break: the comparison over the hall, the Sejmomat logo top right. A scene
        standing still (the same image, from a cache) gives the same frame, not one composed anew."""
        key = ("scene", id(scene[0]), scene[1], scene[2], clock, label, self.credit)
        if self._last[0] == key:
            return self._last[1]
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        if self.logo:
            im.alpha_composite(self.logo, (W - self.logo.width - 24, 22))
        pill = self._cards.get(("pill", label))
        if pill is None:   # navy, the label in spaced capitals (the cards' style)
            f = self.vfont(13, "Bold")
            tw = sum(f.getlength(c) + 1.8 for c in label)
            pill = Image.new("RGBA", (round(tw) + 36, 36), (0, 0, 0, 0))
            pd = ImageDraw.Draw(pill)
            pd.rounded_rectangle((0, 0, pill.width - 1, 35), 10, fill=NAVY + (240,))
            self.spaced(pd, 18, 18, label, f, LIGHT_BLUE, track=1.8)
            self._cards[("pill", label)] = pill
        im.alpha_composite(pill, (CMP_BOX[0], 22))
        if clock:   # beside the break's pill
            d = ImageDraw.Draw(im)
            fb = self.font(18, True)
            cap = fb.getbbox("0")
            x = CMP_BOX[0] + pill.width + 10
            d.rounded_rectangle((x, 22, x + fb.getlength(clock) + 24, 58), 10, fill=YELLOW + (255,))
            d.text((x + 12, 40 + (cap[3] - cap[1]) / 2), clock, font=fb, fill=NAVY, anchor="ls")
        img, x, y = scene
        im.alpha_composite(img, (x, y))
        if self.credit:   # the music playing, credited (CC BY), small, bottom left
            d = ImageDraw.Draw(im)
            fc = self.font(13)
            tw = fc.getlength(self.credit)
            d.rounded_rectangle((CMP_BOX[0], H - 34, CMP_BOX[0] + tw + 24, H - 10), 10, fill=(12, 20, 36, 200))
            d.text((CMP_BOX[0] + 12, H - 22), self.credit, font=fc, fill=(200, 210, 228), anchor="lm")
        out = im.tobytes()
        self._last = (key, out, scene)   # the scene kept, so its id stays its own
        return out

    def holding(self, title, at, left):
        """The screen before the sitting (livestream.py, HOLDING): the sitting, "Start o 10:00" and
        the minutes left, over the panels' dark blue, the logo top right. Opaque: there is no hall
        under it yet."""
        im = Image.new("RGBA", (W, H), (12, 20, 36, 255))
        d = ImageDraw.Draw(im)
        for y in range(H):   # a little lighter towards the top, in the accent
            k = 0.22 * (1 - y / H)
            d.line((0, y, W, y), fill=(*mix((12, 20, 36), ACCENT, k), 255))
        if self.logo:
            im.alpha_composite(self.logo, (W - self.logo.width - 24, 22))
        x = 120
        f = self.font(19, True)
        pill(d, x, 230, "TRANSMISJA WKRÓTCE", f, YELLOW, fg=(12, 20, 36), h=40)
        d.text((x, 270), self.fit(title, self.font(34, True), W - 2 * x), font=self.font(34, True), fill="white")
        d.text((x - 4, 318), f"Start o {at:%H:%M}", font=self.font(96, True), fill=YELLOW)
        soon = f"za {left} min" if left > 0 else "za chwilę"
        d.text((x, 450), f"{soon} · obrady na żywo z wynikami głosowań i informacjami o posłach",
               font=self.font(22), fill=LIGHT_BLUE)
        d.text((x, 486), "sejmomat.pl", font=self.font(22, True), fill="white")
        if self.credit:
            fc = self.font(13)
            d.rounded_rectangle((x, H - 50, x + fc.getlength(self.credit) + 24, H - 26), 10, fill=(12, 20, 36, 255))
            d.text((x + 12, H - 38), self.credit, font=fc, fill=(200, 210, 228), anchor="lm")
        return im

    def thumbnail(self, logo, sitting, when, topics):
        """The broadcast's thumbnail on YouTube (livestream.py, live_chat.publicize): "NA ŻYWO", the
        sitting and day, the day's main items; large, as it is seen small in search. RGB, 1280x720."""
        im = Image.new("RGBA", (W, H), (12, 20, 36, 255))
        d = ImageDraw.Draw(im)
        for y in range(H):
            d.line((0, y, W, y), fill=(*mix((12, 20, 36), ACCENT, 0.35 * (1 - y / H)), 255))
        if logo and Path(logo).exists():
            lg = Image.open(logo).convert("RGBA")
            lg = lg.resize((round(lg.width * 64 / lg.height), 64), Image.LANCZOS)
            im.alpha_composite(lg, (W - lg.width - 56, 52))
        x = 72
        pill(d, x, 88, "NA ŻYWO", self.font(40, True), (214, 40, 57, 255), h=72)
        d.text((x - 6, 150), "Obrady Sejmu", font=self.font(124, True), fill="white")
        d.text((x, 310), self.fit(sitting, self.font(46, True), W - 2 * x), font=self.font(46, True), fill=YELLOW)
        d.text((x, 372), when, font=self.font(36), fill=LIGHT_BLUE)
        y = 460
        for t in topics[:3]:
            f = self.font(38, True)
            text = self.fit(t, f, W - 2 * x - 48)
            d.rounded_rectangle((x, y, x + f.getlength(text) + 48, y + 64), 16, fill=(255, 255, 255, 235))
            d.text((x + 24, y + 32), text, font=f, fill=(12, 20, 36), anchor="lm")
            y += 78
        return im.convert("RGB")

    def clock_pill(self, im, clock):
        """The picture's time, HH:MM, beside the label top left (that is the time "Na mównicy
        od" and the votes are given in; live it is the picture's, ~100 s behind the wall)."""
        if not clock:
            return
        d = ImageDraw.Draw(im)
        f = self.font(18)
        lb = d.textbbox((28, 24), self.label, font=f)
        top, bottom = lb[1] - 7, lb[3] + 7   # the label's own box (base), so the two sit in one line
        right = lb[2] + 8
        fb = self.font(18, True)
        cap = fb.getbbox("0")
        w = fb.getlength(clock)
        d.rounded_rectangle((right + 8, top, right + 8 + w + 22, bottom), 6, fill=(255, 212, 121, 255))
        d.text((right + 19, (top + bottom) / 2 + (cap[3] - cap[1]) / 2), clock, font=fb, fill=(12, 20, 36), anchor="ls")

    def promo_scene(self, card, t, length):
        """A full-screen word about the site in a break (Sejmdle, buycoffee), in the panel over
        the hall: a picture on the left, the headline, a line or two, the address."""
        x0, y0, x1, y1 = CMP_BOX
        pw, ph = x1 - x0, y1 - y0
        key = ("promo-scene", card["url"])
        if key not in self._cards:
            im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            bg = NAVY
            d.rounded_rectangle((0, 0, pw - 1, ph - 1), 24, fill=bg + (245,))
            game = "sejmdle" in card["url"]
            accent = (39, 122, 76) if game else (201, 147, 10)
            for i in range(28, pw - 28):   # inside the rounded corners
                d.line((i, 0, i, 6), fill=mix(bg, accent, 0.9 * (1 - i / pw) ** 0.6) + (255,))
            cx, cy = 250, ph // 2
            if game:
                # the game's name as its tiles, in the clues' colours
                colours = [(39, 122, 76), (201, 147, 10), (107, 107, 112), (39, 122, 76), (184, 84, 26), (39, 121, 184), (39, 122, 76)]
                size, gap = 54, 8
                for i, (ch, c) in enumerate(zip("SEJMDLE", colours)):
                    row, col = divmod(i, 4) if i < 4 else (1, i - 4)
                    x = cx - (4 * size + 3 * gap) // 2 + col * (size + gap) + (0 if row == 0 else (size + gap) // 2)
                    y = cy - size - gap // 2 + row * (size + gap)
                    d.rounded_rectangle((x, y, x + size, y + size), 10, fill=c + (255,))
                    d.text((x + size // 2, y + size // 2), ch, font=self.font(30, True), fill="white", anchor="mm")
            else:
                # a cup of coffee, drawn
                d.rounded_rectangle((cx - 80, cy - 40, cx + 60, cy + 90), 26, fill=(236, 238, 245, 255))
                d.rounded_rectangle((cx + 40, cy - 10, cx + 110, cy + 55), 28, outline=(236, 238, 245, 255), width=14)
                d.ellipse((cx - 76, cy - 52, cx + 56, cy - 26), fill=(120, 72, 40, 255))
                for k in (-40, 0, 40):
                    d.arc((cx - 30 + k - 12, cy - 140, cx - 30 + k + 12, cy - 70), 250, 110, fill=(200, 206, 220, 255), width=5)
            tx = 470
            d.text((tx, 120), card["title"].upper(), font=self.font(18, True), fill=accent if not game else (155, 232, 171))
            for i, line in enumerate(self.wrap(card["headline"], self.font(42, True), pw - tx - 40, 2)):
                d.text((tx, 160 + i * 52), line, font=self.font(42, True), fill="white")
            for i, line in enumerate(self.wrap(card.get("text") or "", self.font(22), pw - tx - 40, 3)):
                d.text((tx, 290 + i * 32), line, font=self.font(22), fill=(205, 212, 225))
            d.text((tx, ph - 120), card["url"], font=self.font(40, True), fill=YELLOW)
            self._cards[key] = im
        if 0.5 <= t <= length - 0.6:   # standing: the image as it is, not a copy each frame
            return self._cards[key], x0, y0
        base = self._cards[key].copy()
        if t < 0.5:
            y0 += round((1 - ease_out_back(clamp(t / 0.5), 1.0)) * 40)
            base.putalpha(base.getchannel("A").point(lambda v, k=clamp(t / 0.35): round(v * k)))
        elif t > length - 0.6:
            base.putalpha(base.getchannel("A").point(lambda v, k=clamp((length - t) / 0.6): round(v * k)))
        return base, x0, y0

    def frame(self, item, topic, vote, panel=None, card=None, chip=None, note=None, clock=None, chair=None, mini=None, role=None,
              lineup=None, speaker=None, timer=None, point=None):
        """One frame: the bar (or, with `speaker`, the speaker card: speaker_base), then the amendment
        panel or the card. timer: (seconds spoken, seconds given or None) for the card's clock. Returns RGBA bytes.
        Most frames are the same as the one before (nothing moves): those are not redrawn."""
        which = None if card is None else next((k for k, c in self._stills.items() if c[1] is card), False)
        if speaker:
            base = self.speaker_base(speaker)
        elif point:
            base = self.point_base(point)
        else:
            self._timer_box = None
            base = self.base(item, topic, vote, chip, note, chair, role)
        # a line too long for the bar scrolls: MARQUEE_SPEED pixels a second, so these frames all differ
        offset = int(time.monotonic() * MARQUEE_SPEED) if self._marquee else None
        tkey = timer and (int(round(timer[0])), timer[1])
        key = ((item, topic, vote, chip, note, clock, chair, role), panel and (panel[0], tuple(panel[1])), which,
               mini and (id(mini[0]), mini[1], mini[2]), offset,
               lineup and (lineup[0], tuple(lineup[1]), lineup[2], round(lineup[3], 2), lineup[4:]),
               (speaker or point) and self._base[0], tkey) if which is not False else None
        if key is not None and self._last[0] == key:
            return self._last[1]
        im = base.copy()
        for strip, x, y, width, period in self._marquee:
            o = offset % period
            im.alpha_composite(strip.crop((o, 0, o + width, strip.height)), (x, y))
        self.clock_pill(im, clock)
        if speaker and timer:
            self.timer(im, *timer)
        if lineup:   # (heads, rows, more, unfold[, end]): who speaks next, standing on the bar
            self.lineup(im, *lineup)
        if panel:
            p = self.panel(*panel)
            im.alpha_composite(p, (W - p.width - 24, 70))
        if mini:
            m, x, y = mini
            im.alpha_composite(m, (x, y))
        if card:
            c, x, y = card
            if x < W:
                # the part of the card already on screen
                im.alpha_composite(c.crop((0, 0, min(c.width, W - x), c.height)), (x, y))
        out = im.tobytes()
        self._last = (key, out)
        return out
