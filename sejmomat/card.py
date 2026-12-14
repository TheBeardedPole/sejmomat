"""Images (PNG) for social media: a voting day's summary, and a club's term
or latest sitting.

The day's card shows what the text posts say (see social.py): the day's
figures, the most contested vote on a law and whose amendments passed. All
cards have the site's address in the footer. Needs Pillow and one of the
fonts in FONTS. MP cards are drawn in the reader's browser instead
(static/card.js), in the same layout.
"""
import re
from collections import Counter
from datetime import date, timedelta
from functools import cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .i18n import ORDINALS, date_fmt
from .config import SITE_URL, TERM
from .social import BILL_AMEND_ROWS, BILL_DIR, CARD_DIR, POST_MAX_AGE, LINE_LABELS, PROPOSER_ROWS, short_title
from .clubs import short as club_short

# Tried in order; the first one installed is used.
FONTS = {
    "regular": ("NotoSans-Regular.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"),
    "bold": ("NotoSans-Bold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"),
}
W, MIN_H = 1200, 675   # at least 16:9; taller when the day has more to show
PAD, GAP, FOOT = 64, 20, 132
# the site's light theme (static/style.css)
BG, SURFACE, TEXT, MUTED, LINE = "#fbfaf8", "#ffffff", "#1d1d1f", "#6b6b70", "#e4e2dd"
YES, NO, ABSTAIN, SPLIT = "#1f7a4d", "#b3261e", "#9a6b00", "#8a8a8f"
FOOT_BG, FOOT_TEXT, FOOT_MUTED = "#1d5fc4", "#ffffff", "#d3e2f8"   # the site's accent colour
LINE_COLOR = {"Y": YES, "N": NO, "A": ABSTAIN, "split": SPLIT}


@cache
def font(weight, size):
    for name in FONTS[weight]:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    raise RuntimeError(f"no font for the summary images; install one of: {', '.join(FONTS[weight])}")


def wrap(text, fnt, width, first_indent=0, max_lines=None):
    """Break text into lines no wider than `width` (the first one shorter by
    `first_indent`); beyond `max_lines` the last line ends with an ellipsis."""
    lines, line = [], ""
    for word in text.split():
        room = width - (first_indent if not lines else 0)
        if line and fnt.getlength(f"{line} {word}") > room:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    lines.append(line)
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
        while lines[-1] and fnt.getlength(lines[-1] + "…") > width:
            lines[-1] = lines[-1].rsplit(" ", 1)[0] if " " in lines[-1] else lines[-1][:-1]
        lines[-1] = lines[-1].rstrip(",;:-–") + "…"
    return lines


def _tiles(s):
    """(number, label, colour) for every figure of the day that is not zero."""
    rows = [(s["votes"], "Głosowania", TEXT),
            (s["lawsPassed"], "Uchwalone ustawy", YES),
            (s["resolutionsPassed"], "Podjęte uchwały", YES),
            (s["billsRejected"], "Odrzucone projekty ustaw", NO),
            (s["amendmentVotes"], "Głosowania nad poprawkami", TEXT),
            (s["amendmentVotesAdopted"], "Przyjęte poprawki i wnioski", YES),
            (s["againstCommitteeRecommendation"], "Rozstrzygnięcia wbrew rekomendacji komisji", ABSTAIN)]
    return [r for r in rows if r[0]]


def header(d, kicker, title, subtitle, photo=None, img=None):
    """Kicker, title and subtitle at the top, and an MP's photo on the right
    when given (pasted into `img`); returns where the content starts."""
    photo_w = 150 if photo else 0
    room = W - 2 * PAD - (photo_w + 32 if photo else 0)
    y = PAD - 8
    d.text((PAD, y), kicker, font=font("bold", 24), fill=MUTED)
    y += 40
    for line in wrap(title, font("bold", 68), room, max_lines=2):
        d.text((PAD, y), line, font=font("bold", 68), fill=TEXT)
        y += 92
    for line in wrap(subtitle, font("regular", 30), room, max_lines=3):
        d.text((PAD, y), line, font=font("regular", 30), fill=MUTED)
        y += 42
    if photo:
        h = round(photo_w * 1.25)
        # cover the box, keeping the photo's proportions, with rounded corners
        scale = max(photo_w / photo.width, h / photo.height)
        pic = photo.convert("RGB").resize((round(photo.width * scale), round(photo.height * scale)))
        pic = pic.crop(((pic.width - photo_w) // 2, 0, (pic.width - photo_w) // 2 + photo_w, h))
        mask = Image.new("L", (photo_w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, photo_w - 1, h - 1), 18, fill=255)
        img.paste(pic, (W - PAD - photo_w, PAD), mask)
        y = max(y, PAD + h + 8)
    return y + 22


def tiles(d, y, rows):
    """Figures as tiles, three to a row: [(number, label, colour)], or with a
    fourth item, a tier N for a "TOP N%" badge; returns the y below them."""
    tile_w, tile_h = (W - 2 * PAD - 2 * GAP) // 3, 172
    for i, (number, label, color, *badge) in enumerate(rows):
        x, ty = PAD + (i % 3) * (tile_w + GAP), y + (i // 3) * (tile_h + GAP)
        d.rounded_rectangle((x, ty, x + tile_w, ty + tile_h), 18, fill=SURFACE, outline=LINE, width=2)
        size = 60
        if badge and badge[0]:
            # a pill in the top right corner, in the site's blue; a number too
            # wide to sit beside it ("100,0%") is set smaller
            f, text = font("bold", 22), f"TOP {badge[0]}%"
            bw = round(f.getlength(text)) + 28
            while size > 40 and font("bold", size).getlength(str(number)) > tile_w - 24 - 20 - bw - 12:
                size -= 2
            d.rounded_rectangle((x + tile_w - 20 - bw, ty + 22, x + tile_w - 20, ty + 58), 18, fill=FOOT_BG)
            d.text((x + tile_w - 20 - bw / 2, ty + 40), text, font=f, fill=FOOT_TEXT, anchor="mm")
        # the number's baseline stays where a 60-pixel one has it
        d.text((x + 24, ty + 12 + font("bold", 60).getmetrics()[0]), str(number), font=font("bold", size), fill=color, anchor="ls")
        for k, line in enumerate(wrap(label, font("regular", 24), tile_w - 48, max_lines=2)):
            d.text((x + 24, ty + 94 + k * 31), line, font=font("regular", 24), fill=MUTED)
    return y + -(-len(rows) // 3) * (tile_h + GAP) + GAP


def result_bar(img, x, y, width, parts, height=26):
    """Shares as one rounded bar: parts are [(number, colour)]."""
    total, bx = sum(p[0] for p in parts) or 1, 0
    bar, mask = Image.new("RGB", (width, height), LINE), Image.new("L", (width, height), 0)
    for n, color in parts:
        seg = round(width * n / total)
        ImageDraw.Draw(bar).rectangle((bx, 0, bx + seg, height), fill=color)
        bx += seg
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, height - 1), height // 2, fill=255)
    img.paste(bar, (x, y), mask)


def footer(img, y, height=None, link=None):
    """Crop the card below its content and add the band with the site's address. height: a fixed size
    instead (the bill posts' cards, alike for X's two-image layout); link: a page's short address
    ("sejmomat.pl/2704") in place of the site's."""
    height = height or max(MIN_H, y + PAD - GAP + FOOT)
    img = img.crop((0, 0, W, height))
    d = ImageDraw.Draw(img)
    d.rectangle((0, height - FOOT, W, height), fill=FOOT_BG)
    mid, lead = height - FOOT // 2 + 16, "Zobacz więcej na "   # the text's baseline
    address = link or "sejmomat.pl"
    size = 50
    while size > 28 and font("regular", 36).getlength(lead) + font("bold", size).getlength(address) > W - 2 * PAD - 300:
        size -= 2
    d.text((PAD, mid), lead, font=font("regular", 36), fill=FOOT_TEXT, anchor="ls")
    d.text((PAD + font("regular", 36).getlength(lead), mid), address, font=font("bold", size), fill=FOOT_TEXT, anchor="ls")
    logo = _logo()
    if logo:
        # the site's wordmark over the data credit, on the right of the band
        img.paste(logo, (W - PAD - logo.width, height - FOOT + 30), logo)
        d.text((W - PAD, height - 30), "Dane: API Sejmu RP", font=font("regular", 22), fill=FOOT_MUTED, anchor="rs")
    else:
        d.text((W - PAD, mid), "Dane: API Sejmu RP", font=font("regular", 24), fill=FOOT_MUTED, anchor="rs")
    return img


@cache
def _logo(height=40):
    """static/logo-white.png (made by brand/make.py) at `height`, or None."""
    path = Path(__file__).resolve().parent.parent / "static" / "logo-white.png"
    if not path.exists():
        return None
    logo = Image.open(path).convert("RGBA")
    return logo.resize((round(logo.width * height / logo.height), height), Image.LANCZOS)


def render(s):
    """The card for one summary (as built by social.summarize)."""
    img = Image.new("RGB", (W, 3000), BG)
    d = ImageDraw.Draw(img)
    inner = W - 2 * PAD
    y = header(d, "PODSUMOWANIE DNIA W SEJMIE", date_fmt("pl")(s["day"]), f"{s['sitting']}. posiedzenie Sejmu")
    y = tiles(d, y, _tiles(s))

    def panel(height):
        d.rounded_rectangle((PAD, y, W - PAD, y + height), 18, fill=SURFACE, outline=LINE, width=2)

    # the most contested vote on a law
    law = s["mostContestedLaw"]
    if law:
        x, width = PAD + 28, inner - 56
        title = wrap(short_title(law["title"]), font("bold", 34), width, max_lines=2)
        sides = [(k, label, ", ".join(law["lines"][k])) for k, label in LINE_LABELS if law["lines"].get(k)]
        side_lines = [wrap(clubs, font("regular", 26), width, first_indent=font("bold", 26).getlength(f"{label}: "))
                      for _, label, clubs in sides]
        panel(28 + 38 + len(title) * 46 + 14 + 26 + 16 + 40 + 10 + sum(len(l) for l in side_lines) * 36 + 22)
        ty = y + 28
        d.text((x, ty), "NAJBARDZIEJ SPORNE GŁOSOWANIE NAD USTAWĄ", font=font("bold", 22), fill=MUTED)
        ty += 38
        for line in title:
            d.text((x, ty), line, font=font("bold", 34), fill=TEXT)
            ty += 46
        ty += 14
        # the result as a bar: for, against, abstained
        parts = [(law["yes"], YES, "za"), (law["no"], NO, "przeciw"), (law["abstain"], ABSTAIN, "wstrz.")]
        result_bar(img, x, ty, width, [(n, color) for n, color, _ in parts])
        ty += 26 + 16
        tx = x
        for i, (n, color, word) in enumerate(parts):
            text = f"{n} {word}"
            d.text((tx, ty), text, font=font("bold", 28), fill=color)
            tx += font("bold", 28).getlength(text)
            if i < 2:
                d.text((tx, ty), "  ·  ", font=font("regular", 28), fill=MUTED)
                tx += font("regular", 28).getlength("  ·  ")
        if not law["passed"]:
            d.text((x + width, ty), "projekt odrzucony", font=font("bold", 28), fill=NO, anchor="ra")
        ty += 40 + 10
        for (k, label, _), lines in zip(sides, side_lines):
            d.text((x, ty), f"{label}:", font=font("bold", 26), fill=LINE_COLOR[k])
            indent = font("bold", 26).getlength(f"{label}: ")
            for i, line in enumerate(lines):
                d.text((x + (indent if i == 0 else 0), ty), line, font=font("regular", 26), fill=TEXT)
                ty += 36
        y = ty + 22 + GAP

    # whose amendments passed: adopted / voted on, in two columns
    rows = s["amendmentProposers"]
    if any(r["proposer"] != "(nieustalony)" for r in rows):
        shown = [(club_short(r["proposer"]), r["adopted"], r["voted"]) for r in rows[:PROPOSER_ROWS]]
        rest = rows[PROPOSER_ROWS:]
        if rest:
            shown.append(("pozostali", sum(r["adopted"] for r in rest), sum(r["voted"] for r in rest)))
        x, width = PAD + 28, inner - 56
        col_w, per_col = (width - 48) // 2, -(-len(shown) // 2)
        panel(28 + 44 + per_col * 46 + 18)
        ty = y + 28
        d.text((x, ty), "CZYJE POPRAWKI PRZESZŁY?", font=font("bold", 22), fill=MUTED)
        d.text((x + width, ty), "przyjęte / głosowane", font=font("regular", 22), fill=MUTED, anchor="ra")
        ty += 44
        for i, (name, adopted, voted) in enumerate(shown):
            cx, cy = x + (i // per_col) * (col_w + 48), ty + (i % per_col) * 46
            value = f"{adopted}/{voted}"
            d.text((cx + col_w, cy), value, font=font("bold", 26), fill=TEXT, anchor="ra")
            bar_x, bar_w = cx + col_w - 110 - 150, 150
            d.text((cx, cy), wrap(name, font("regular", 26), bar_x - cx - 16, max_lines=1)[0], font=font("regular", 26), fill=TEXT)
            d.rounded_rectangle((bar_x, cy + 13, bar_x + bar_w, cy + 25), 6, fill=LINE)
            if adopted:
                d.rounded_rectangle((bar_x, cy + 13, bar_x + max(12, round(bar_w * adopted / voted)), cy + 25), 6, fill=YES)
        y = ty + per_col * 46 + 18 + GAP

    return footer(img, y)


def write_cards(summaries, site):
    """Write CARD_DIR/<day>.png for every summary and note it in the summary
    as "image" (its address) and "imageSize"."""
    (site / CARD_DIR).mkdir(parents=True, exist_ok=True)
    for s in summaries:
        img = render(s)
        img.save(site / CARD_DIR / f"{s['day']}.png", optimize=True)
        s["image"], s["imageSize"] = f"{SITE_URL}{CARD_DIR}/{s['day']}.png", list(img.size)


# ------------------------------------------------------------- one law decided (social.bill_posts)

BILL_KICKER = {"passed": ("USTAWA UCHWALONA", YES), "rejected": ("PROJEKT ODRZUCONY", NO),
               "rejected_first": ("ODRZUCONY W PIERWSZYM CZYTANIU", NO), "senate": ("POPRAWKI SENATU", MUTED),
               "senate_kept": ("USTAWA ZOSTAJE MIMO WNIOSKU SENATU", YES), "senate_dropped": ("USTAWA ODRZUCONA NA WNIOSEK SENATU", NO),
               "veto_overridden": ("WETO ODRZUCONE", YES), "veto_upheld": ("WETO UTRZYMANE", NO)}


def _counts(d, x, y, parts, size=28):
    """"273 za · 151 przeciw · 18 wstrz." in the colours of the bar."""
    for i, (n, color, word) in enumerate(parts):
        text = f"{n} {word}"
        d.text((x, y), text, font=font("bold", size), fill=color)
        x += font("bold", size).getlength(text)
        if i < len(parts) - 1:
            d.text((x, y), "  ·  ", font=font("regular", size), fill=MUTED)
            x += font("regular", size).getlength("  ·  ")


BILL_H = 1372   # both images of a bill's post: 1200 x 1372 (7:8), the shape of each half of X's two-image layout


def bill_result(b):
    """The first image: what was decided, the vote as a bar, the amendments adopted (whose), and for a
    law that stays its AI summary (as many whole sentences as fit); a fixed size, the law's address below."""
    img = Image.new("RGB", (W, BILL_H), BG)
    d = ImageDraw.Draw(img)
    inner, (word, color) = W - 2 * PAD, BILL_KICKER[b["result"]]
    y = header(d, f"GŁOSOWANIE W SEJMIE · {date_fmt('pl')(b['day']).upper()}", b["short"][:1].upper() + b["short"][1:],
               f"{b['sitting']}. posiedzenie Sejmu · głosowanie nr {b['votingNumber']}")
    top = y   # where the content starts: centred below the header at the end (_centred)
    x, width = PAD + 28, inner - 56
    if b["yes"] is not None:
        d.rounded_rectangle((PAD, y, W - PAD, y + 196), 18, fill=SURFACE, outline=LINE, width=2)
        d.text((x, y + 28), word, font=font("bold", 40), fill=color)
        yes = b.get("yesWord", "za")
        parts = [(b["yes"], YES, yes), (b["no"], NO, "przeciw"), (b["abstain"], ABSTAIN, "wstrz.")]
        result_bar(img, x, y + 92, width, [(n, c) for n, c, _ in parts])
        _counts(d, x, y + 134, parts, size=28 if yes == "za" else 24)
        y += 196 + GAP
    else:
        d.text((PAD, y), word, font=font("bold", 40), fill=color)
        y += 64
    if b["amendmentVotes"]:
        rows = b["adopted"][:BILL_AMEND_ROWS if not b.get("ai") else 3]   # with a summary below, fewer rows
        more = len(b["adopted"]) - len(rows)
        h = 28 + 44 + 60 + len(rows) * 42 + (42 if more else 0) + 18
        d.rounded_rectangle((PAD, y, W - PAD, y + h), 18, fill=SURFACE, outline=LINE, width=2)
        ty = y + 28
        d.text((x, ty), "PRZYJĘTE POPRAWKI" if b["result"] == "senate" else "POPRAWKI", font=font("bold", 22), fill=MUTED)
        ty += 44
        n, k = b["amendmentVotes"], b["amendmentVotesAdopted"]
        d.text((x, ty), f"przyjęte {k} z {n}", font=font("bold", 40), fill=TEXT)
        bar_x = x + round(font("bold", 40).getlength(f"przyjęte {k} z {n}")) + 32
        result_bar(img, bar_x, ty + 16, x + width - bar_x, [(k, YES), (n - k, LINE)], height=18)
        ty += 60
        for a in rows:
            d.text((x, ty), a["what"][:1].upper() + a["what"][1:], font=font("regular", 28), fill=TEXT)
            if a["by"]:
                d.text((x + width, ty), a["by"], font=font("bold", 26), fill=MUTED, anchor="ra")
            ty += 42
        if more:
            d.text((x, ty), f"… i {more} więcej", font=font("regular", 26), fill=MUTED)
        y += h + GAP
    if b.get("ai"):
        # the AI summary: whole sentences, as many as fit above the footer
        bottom = BILL_H - FOOT - PAD + 12
        f_ai, step = font("regular", 28), 40
        room_lines = max(0, (bottom - y - 28 - 44 - 28) // step)
        sentences = re.split(r"(?<=[.!?])\s+", b["ai"].strip())
        lines, taken = [], []
        for sent in sentences:
            got = wrap(" ".join(taken + [sent]), f_ai, width)
            if len(got) > room_lines:
                break
            taken.append(sent)
            lines = got
        if not lines and room_lines:   # one long sentence: cut to the room there is
            lines = wrap(b["ai"], f_ai, width, max_lines=room_lines)
        if lines:
            h = 28 + 44 + len(lines) * step + 22
            d.rounded_rectangle((PAD, y, W - PAD, y + h), 18, fill=SURFACE, outline=LINE, width=2)
            # a law the Sejm turned down was only ever a bill
            heading = "O CZYM BYŁ PROJEKT" if b["result"] in ("rejected", "rejected_first") else "O CZYM JEST USTAWA"
            d.text((x, y + 28), heading, font=font("bold", 22), fill=MUTED)
            tag = "STRESZCZENIE AI"
            tw = font("bold", 18).getlength(tag) + 24
            d.rounded_rectangle((x + width - tw, y + 24, x + width, y + 56), 16, fill=(110, 76, 196))
            d.text((x + width - tw / 2, y + 40), tag, font=font("bold", 18), fill="white", anchor="mm")
            ty = y + 28 + 44
            for line in lines:
                d.text((x, ty), line, font=f_ai, fill=TEXT)
                ty += step
            y += h + GAP
    return footer(_centred(img, top, y), 0, height=BILL_H, link=b.get("link"))


def _centred(img, top, end):
    """The part of a fixed-size card between its header (top) and the end of its content moved down to the
    middle of the room above the footer, so a short card (no amendments, no summary) is not top-heavy."""
    room = BILL_H - FOOT - top
    used = end - top
    shift = max(0, (room - used) // 2 - GAP)
    if shift <= 0:
        return img
    block = img.crop((0, top, W, end))
    ImageDraw.Draw(img).rectangle((0, top, W, end + shift), fill=BG)
    img.paste(block, (0, top + shift))
    return img


def bill_clubs(b):
    """The second image: each club's votes as a bar (for, against, abstained), largest club first, the
    rows spread to fill the same fixed size as the first image; the law's address below."""
    img = Image.new("RGB", (W, BILL_H), BG)
    d = ImageDraw.Draw(img)
    word, color = BILL_KICKER[b["result"]]
    y = header(d, "JAK GŁOSOWAŁY KLUBY", b["short"][:1].upper() + b["short"][1:],
               f"{word.capitalize()}: {b['yes']} {b.get('yesWord', 'za')}, {b['no']} przeciw, {b['abstain']} wstrz.")
    x, width = PAD + 28, W - 2 * PAD - 56
    name_w, num_w = 250, 250
    bottom = BILL_H - FOOT - PAD - 30
    n = max(1, len(b["clubs"]))
    row = max(48, min(76, (bottom - y - 28 - 10) // n))
    h = 28 + n * row + 10
    d.rounded_rectangle((PAD, y, W - PAD, y + h), 18, fill=SURFACE, outline=LINE, width=2)
    ty = y + 28
    for c in b["clubs"]:
        cy = ty + row // 2
        d.text((x, cy), c["club"], font=font("bold", 28), fill=TEXT, anchor="lm")
        bar_x, bar_w = x + name_w, width - name_w - num_w
        result_bar(img, bar_x, cy - 11, bar_w, [(c["Y"], YES), (c["N"], NO), (c["A"], ABSTAIN)], height=22)
        nx = x + width
        for text, col in reversed([(str(c["Y"]), YES), (str(c["N"]), NO), (str(c["A"]), ABSTAIN)]):
            d.text((nx, cy), text, font=font("bold", 28), fill=col, anchor="rm")
            nx -= 80
        ty += row
    d.text((x + width, y + h + 12), f"{b.get('yesWord', 'za')} · przeciw · wstrz.", font=font("regular", 22), fill=MUTED, anchor="ra")
    return footer(img, 0, height=BILL_H, link=b.get("link"))


def write_bill_cards(summaries, site):
    """Write BILL_DIR/<key>-1.png (the result) and -2.png (the clubs, when the law had a vote on the
    whole) for every law in the summaries; noted in each as "images" and "imageSizes"."""
    (site / BILL_DIR).mkdir(parents=True, exist_ok=True)
    # only days still young enough to post (social.POST_MAX_AGE): no hundreds of images a build for nothing
    oldest = (date.today() - timedelta(days=POST_MAX_AGE + 1)).isoformat()
    for s in summaries:
        if s["day"] < oldest:
            continue
        for b in s.get("bills", []):
            imgs = [bill_result(b)] + ([bill_clubs(b)] if b["clubs"] else [])
            b["images"], b["imageSizes"] = [], []
            for i, img in enumerate(imgs, 1):
                img.save(site / BILL_DIR / f"{b['key']}-{i}.png", optimize=True)
                b["images"].append(f"{SITE_URL}{BILL_DIR}/{b['key']}-{i}.png")
                b["imageSizes"].append(list(img.size))


# ------------------------------------------------------------- clubs

CLUB_DIR = "dane/karty/klub"   # within the site
CLUB_CARDS = (("kadencja", "Kadencja"), ("posiedzenie", "Ostatnie posiedzenie"))  # file suffix, label


def pct(x):
    return f"{x * 100:.1f}%".replace(".", ",")


def club_term(c, proposed, label):
    """A club's term: members, cohesion, effectiveness, speeches, amendments,
    and the clubs it votes with most."""
    img = Image.new("RGB", (W, 3000), BG)
    d = ImageDraw.Draw(img)
    fmt = date_fmt("pl")
    subtitle = c["name"] if c["name"] != c["id"] else ""
    subtitle += f"{' · ' if subtitle else ''}głosowania od {fmt(c['first'])} do {fmt(c['last'])}"
    y = header(d, f"PODSUMOWANIE KADENCJI · {TERM}. KADENCJA SEJMU", label(c["id"]), subtitle)
    sp = c.get("speeches") or {}
    adopted = sum(1 for v in proposed if v["outcome_class"] == "adopted")
    rows = [(len(c["members"]), "obecnych członków" if c["current"] else "członków (klub już nie istnieje)", TEXT),
            (pct(c["cohesion"]), "spójność w głosowaniach", TEXT),
            (pct(c["effectiveness"]), "skuteczność: wygrane głosowania", YES),
            (len(c["split"]), "głosowań z podziałem w klubie", ABSTAIN),
            ((sp.get("spoken") or 0) + (sp.get("written") or 0), "wystąpień na sali plenarnej", TEXT),
            (f"{adopted} z {len(proposed)}", "zgłoszonych poprawek i wniosków przeszło", TEXT)]
    y = tiles(d, y, [r for r in rows if r[0] not in (0, "0/0")])
    allies = c["agreement"][:5]
    if allies:
        x, width = PAD + 28, W - 2 * PAD - 56
        d.rounded_rectangle((PAD, y, W - PAD, y + 28 + 44 + len(allies) * 46 + 18), 18, fill=SURFACE, outline=LINE, width=2)
        ty = y + 28
        d.text((x, ty), "NAJCZĘŚCIEJ GŁOSUJE TAK JAK", font=font("bold", 22), fill=MUTED)
        d.text((x + width, ty), "zgodność linii klubów", font=font("regular", 22), fill=MUTED, anchor="ra")
        ty += 44
        for o in allies:
            bar_x, bar_w = x + 300, width - 300 - 120
            d.text((x, ty), label(o["club"]), font=font("regular", 26), fill=TEXT)
            d.rounded_rectangle((bar_x, ty + 13, bar_x + bar_w, ty + 25), 6, fill=LINE)
            d.rounded_rectangle((bar_x, ty + 13, bar_x + max(12, round(bar_w * o["rate"])), ty + 25), 6, fill=YES)
            d.text((x + width, ty), pct(o["rate"]), font=font("bold", 26), fill=TEXT, anchor="ra")
            ty += 46
        y = ty + 18 + GAP
    return footer(img, y)


def club_sitting(c, votes, label):
    """A club's latest sitting: its line in the votes, splits, ballots not cast, breaks of the line."""
    x = c["sittings"][0]
    img = Image.new("RGB", (W, 3000), BG)
    d = ImageDraw.Draw(img)
    fmt = date_fmt("pl")
    first, last = votes[0]["date"], votes[-1]["date"]
    when = fmt(first) if first[:10] == last[:10] else f"{fmt(first)} – {fmt(last)}"
    y = header(d, "OSTATNIE POSIEDZENIE SEJMU", label(c["id"]), f"{x['sitting']}. posiedzenie · {when}")
    missed = x["X"] / (x["X"] + x["cast"]) if x["X"] + x["cast"] else 0
    # abstaining as the club's line is rare; it shows in the bar below
    y = tiles(d, y, [(x["votes"], "głosowań", TEXT), (x["Y"], "razy linia klubu: za", YES),
                     (x["N"], "razy linia klubu: przeciw", NO), (x["split"], "razy klub podzielony", SPLIT),
                     (pct(missed), "głosów nieoddanych przez posłów klubu", TEXT), (x["rebels"], "wyłamań z linii klubu", TEXT)])
    width = W - 2 * PAD - 56
    d.rounded_rectangle((PAD, y, W - PAD, y + 28 + 38 + 26 + 16 + 40 + 18), 18, fill=SURFACE, outline=LINE, width=2)
    ty = y + 28
    d.text((PAD + 28, ty), "LINIA KLUBU W GŁOSOWANIACH", font=font("bold", 22), fill=MUTED)
    ty += 38
    parts = [(x["Y"], YES, "za"), (x["N"], NO, "przeciw"), (x["A"], ABSTAIN, "wstrz."), (x["split"], SPLIT, "podzielony")]
    result_bar(img, PAD + 28, ty, width, [(n, color) for n, color, _ in parts])
    ty += 26 + 16
    tx = PAD + 28
    for i, (n, color, word) in enumerate(parts):
        text = f"{n} {word}"
        d.text((tx, ty), text, font=font("bold", 28), fill=color)
        tx += font("bold", 28).getlength(text) + font("regular", 28).getlength("  ·  ")
        if i < len(parts) - 1:
            d.text((tx - font("regular", 28).getlength("  ·  "), ty), "  ·  ", font=font("regular", 28), fill=MUTED)
    return footer(img, ty + 40 + 18 + GAP)


def club_labels(club_rows):
    """A club's short name, or its id where two share one (Polska2050 and
    Polska2050-TD are both "Polska 2050")."""
    shorts = Counter(club_short(c["id"]) for c in club_rows)
    return lambda club: club_short(club) if shorts[club_short(club)] < 2 else club.replace("_", " ")


def write_club_cards(club_rows, by_proposer, sittings, site):
    """Write CLUB_DIR/<slug>-kadencja.png and -posiedzenie.png for every club
    and note them in the club's row as "cards": [(label, address in the site)]."""
    (site / CLUB_DIR).mkdir(parents=True, exist_ok=True)
    label = club_labels(club_rows)
    for c in club_rows:
        made = [("kadencja", club_term(c, by_proposer.get(c["id"], []), label))]
        if c["sittings"]:
            made.append(("posiedzenie", club_sitting(c, sittings[c["sittings"][0]["sitting"]], label)))
        c["cards"] = []
        for suffix, img in made:
            path = f"{CLUB_DIR}/{c['slug']}-{suffix}.png"
            img.save(site / path, optimize=True)
            c["cards"].append((dict(CLUB_CARDS)[suffix], path))


# ------------------------------------------------------------- MPs and ministers
# (an MP's card is also drawn in the browser, static/card.js, in the same layout)

def chips(img, d, y, heading, words):
    """Words as chips in a panel, as many rows as they need; returns the y below."""
    x0, width, f = PAD + 28, W - 2 * PAD - 56, font("regular", 28)
    rows, rx = [[]], 0
    for w in words:
        cw = f.getlength(w) + 36
        if rx + cw > width and rows[-1]:
            rows.append([])
            rx = 0
        rows[-1].append((w, rx, cw))
        rx += cw + 12
    d.rounded_rectangle((PAD, y, W - PAD, y + 28 + 44 + len(rows) * 58 + 14), 18, fill=SURFACE, outline=LINE, width=2)
    ty = y + 28
    d.text((x0, ty), heading, font=font("bold", 22), fill=MUTED)
    ty += 44
    for row in rows:
        for w, rx2, cw in row:
            d.rounded_rectangle((x0 + rx2, ty, x0 + rx2 + cw, ty + 46), 23, fill=BG, outline=LINE, width=2)
            d.text((x0 + rx2 + 18, ty + 7), w, font=f, fill=TEXT)
        ty += 58
    return ty + 14 + GAP


# under an MP's tiles when any carries a "TOP N%" badge (sejmomat/build.py, mp_standing)
STANDING_NOTE = "TOP N% – w gronie N% obecnych posłów z najwyższym wynikiem"

SERIES_TAG = "#SejmOdADoZ"   # the A-to-Z series of MP posts (sejmomat/posts.py)


def terms_label(terms):
    """"pierwsza kadencja", "szósta kadencja", or "ósma kadencja od 1997" when
    the record reaches back to the oldest term the API has (there may be earlier ones)."""
    n = len(terms)
    word = ORDINALS[n - 1] if n <= len(ORDINALS) else f"{n}."
    return f"{word} kadencja" + (" od 1997" if n > 1 and min(terms) <= 3 else "")


def mp_term(r, photo=None, tag=None):
    """An MP's term: turnout, missed votes, breaks of the club line, speeches,
    questions to the government, amendments signed, characteristic words."""
    img = Image.new("RGB", (W, 3000), BG)
    d = ImageDraw.Draw(img)
    mp, sp, q = r["mp"], r.get("speeches") or {}, r.get("q_stats") or {}
    subtitle = " · ".join(x for x in (club_short(mp.get("club") or ""), mp.get("districtName") and f"okręg {mp['districtName']}",
                                      r.get("terms") and terms_label(r["terms"])) if x)
    kicker = "PODSUMOWANIE KADENCJI · POSEŁ NA SEJM"
    y = header(d, kicker, mp["firstLastName"], subtitle, photo, img)
    if tag:
        # the series' hashtag after the kicker, in the site's blue
        x = PAD + font("bold", 24).getlength(kicker)
        d.text((x, PAD - 8), " · ", font=font("bold", 24), fill=MUTED)
        d.text((x + font("bold", 24).getlength(" · "), PAD - 8), tag, font=font("bold", 24), fill=FOOT_BG)
    missed, top = r["eligible"] - r["cast"], r.get("standing") or {}
    rows = [(pct(r["turnout"]), f"udział w głosowaniach ({r['cast']} z {r['eligible']})", TEXT, top.get("turnout")),
            (missed, "opuszczonych głosowań", ABSTAIN if missed else TEXT),
            (r["rebel_count"], f"wyłamań z linii klubu ({pct(r['rebel_rate'])})", TEXT),
            ((sp.get("spoken") or 0) + (sp.get("written") or 0), "wystąpień na sali plenarnej", TEXT, top.get("speeches")),
            (q.get("int", 0) + q.get("zap", 0), "interpelacji i zapytań poselskich", TEXT, top.get("questions"))]
    if r["signed"]:
        # neutral colour: whether amendments pass says more about the majority than about the MP
        rows.append((f"{r['signed_adopted']} z {len(r['signed'])}", "podpisanych poprawek i wniosków przeszło", TEXT))
    y = tiles(d, y, rows)
    if top:
        d.text((PAD, y - 6), STANDING_NOTE, font=font("regular", 22), fill=MUTED)
        y += 34
    words = [w for w, _, _ in sorted(sp.get("cloud") or [], key=lambda c: -c[1])][:12]
    if words:
        y = chips(img, d, y, "CHARAKTERYSTYCZNE SŁOWA W WYSTĄPIENIACH", words)
    return footer(img, y)


def minister(t, deadline):
    """How a minister answers MPs' interpellations and written questions."""
    img = Image.new("RGB", (W, 3000), BG)
    d = ImageDraw.Draw(img)
    name = t["name"][:1].upper() + t["name"][1:]
    y = header(d, f"JAK ODPOWIADA RZĄD · {TERM}. KADENCJA SEJMU", name,
               f"Interpelacje i zapytania poselskie; na odpowiedź minister ma {deadline} dni")
    received = t["received"] or 1
    y = tiles(d, y, [(t["received"], "pytań od posłów", TEXT),
                     (pct(t["answered"] / received), "z odpowiedzią", YES),
                     (f"{t['median']} dni" if t["median"] is not None else "—", "typowy czas odpowiedzi (mediana)", TEXT),
                     (t["late"], "odpowiedzi po terminie", ABSTAIN if t["late"] else TEXT),
                     (t["prolonged"], "razy przedłużono termin", TEXT),
                     (t["overdue"], "pytań bez odpowiedzi po terminie", NO if t["overdue"] else TEXT)])
    return footer(img, y)
