"""Short names of voting kinds, in place of the API's long topic wording where a vote is listed (the
December 2026 sitting series: "nasze krótsze, żeby się mieściły"). The first rule whose pattern matches
the whole topic wins; a topic no rule knows stays as the API has it, capitalised. Each short name is a
gettext msgid with "{0}" for what the topic supplies (numbers, a person's name), so English pages get
"Amendment 3" or "Election of Artura Kotowskiego" (names stay as the topic writes them); templates use the
filter `short_name`, set in build.py with the page's translator."""
import re

from .i18n import N_

# (pattern on the API's topic, short name, sure?)
RULES = [
    (r"wniosek o przystąpienie do trzeciego czytania bez kierowania projektu do komisji", N_("III czytanie bez komisji"), True),
    (r"wniosek o przystąpienie do drugiego czytania bez kierowania projektu do komisji", N_("II czytanie bez komisji"), True),
    (r"wniosek o odrzucenie w całości projektu", N_("Wniosek o odrzucenie"), True),
    (r"wniosek o odrzucenie projektu w pierwszym czytaniu", N_("Odrzucenie w I czytaniu"), True),
    (r"głosowanie nad całością projektu", N_("Całość projektu"), True),
    (r"głosowanie nad całością projektu uchwały", N_("Całość projektu uchwały"), True),
    (r"wniosek o skrócenie terminu, o którym mowa w art\. .*", N_("Skrócenie terminu"), True),
    (r"poprawka (?:nr )?(\d+\w?)", N_("Poprawka {0}"), True),
    (r"poprawki (?:nr )?(.+)", N_("Poprawki {0}"), True),
    (r"wniosek mniejszości (?:nr )?(\d+\w?)", N_("Wniosek mniejszości {0}"), True),
    (r"wnioski mniejszości (?:nr )?(.+)", N_("Wnioski mniejszości {0}"), True),
    (r"wniosek o przerwę", N_("Wniosek o przerwę"), True),
    (r"wniosek o odroczenie posiedzenia", N_("Wniosek o odroczenie"), True),
    (r"wniosek o zamknięcie posiedzenia", N_("Zamknięcie posiedzenia"), True),
    (r"głosowanie nad przyjęciem wniosku z druku (?:nr )?(\d\S*)", N_("Wniosek z druku {0}"), True),
    (r"(?:głosowanie nad przyjęciem wniosku|wniosek o przyjęcie wniosku) z druku(?: nr)?", N_("Wniosek z druku"), True),
    (r"głosowanie kworum", N_("Kworum"), True),
    (r"wniosek o stwierdzenie kworum", N_("Stwierdzenie kworum"), True),
    (r"wyznaczenie przedstawiciela w .*", N_("Wyznaczenie przedstawiciela"), True),
    # the user's choices of 23 December 2026 (the review of the topics left whole)
    (r"(?:głosowanie nad przyjęciem wniosku|wniosek) o uzupełnienie porządku dziennego", N_("Uzupełnienie porządku"), True),
    (r"ustalenie czas(?:ów debat|u debaty)", N_("Czas debat"), True),
    (r"(?:głosowanie nad (?:przyjęciem wniosku|wnioskiem)|wniosek) o wyrażenie wotum nieufności.*", N_("Wotum nieufności"), True),
    (r"(?:głosowanie nad wnioskiem|wniosek) o odrzucenie informacji", N_("Odrzucenie informacji"), True),
    (r"głosowanie nad (?:wnioskiem o ponowne uchwalenie|ponownym uchwaleniem) ustawy(?: w brzmieniu dotychczasowym)?",
     N_("Odrzucenie weta"), True),
    # a person elected or appointed, named as the topic has them (not declined): "Wybór Artura Kotowskiego"
    (r"głosowanie nad kandydaturą (?:(?:Pana|Pani|p\.) )?(.+?) na stanowisko .*", N_("Wybór {0}"), True),
    (r"(?:głosowanie nad powołaniem|powołanie) (?:(?:Pana|Pani|p\.) )?(\w[\w-]*(?: \w[\w-]*)+?) na .*", N_("Wybór {0}"), True),
    (r"wybór posła (\w[\w-]*(?: \w[\w-]*)+?) (?:na|jako) .*", N_("Wybór {0}"), True),
]
# names followed by a list of numbers: "1-3, 5-6 oraz 8-9" reads "1-3, 5-6 i 8-9" ("and" in English)
NUMBERED = {N_("Poprawki {0}"), N_("Wnioski mniejszości {0}")}
# on the Senate's amendments the Sejm votes on rejecting them ("za" rejects)
SENATE = {N_("Poprawka {0}"): N_("Odrzucenie poprawki Senatu {0}"), N_("Poprawki {0}"): N_("Odrzucenie poprawek Senatu {0}")}
# the word before a list's last number, as the page's language writes it
AND = N_("i")


def numbers_joined(numbers, t):
    """Numbers as a sentence lists them: commas, "i" before the last; None if it is not a list of numbers."""
    parts = [p for p in re.split(r",\s*|\s+(?:i|oraz)\s+", numbers) if p]
    if len(parts) < 2 or not all(re.fullmatch(r"\d+\w?(?:-\d+\w?)?", p) for p in parts):
        return None
    return ", ".join(parts[:-1]) + f" {t(AND)} " + parts[-1]


def short_name(topic, senate=False, t=None):
    """The short name of a vote's kind. `senate`: the vote is on the Senate's amendments. `t`: the page's
    gettext (Polish when left out); a topic no rule knows is given as written, capitalised, in any language."""
    t = t or (lambda s: s)
    text = re.sub(r"\s+", " ", topic or "").strip().rstrip(".")
    for pattern, name, _sure in RULES:
        m = re.fullmatch(pattern, text, re.I)
        if not m:
            continue
        args = list(m.groups())
        if name in NUMBERED:   # words after "Poprawki" rather than numbers stay as the topic writes them
            args[0] = numbers_joined(args[0], t) or args[0]
        if senate and name in SENATE:
            name = SENATE[name]
        return t(name).format(*args)
    # a Senate amendment no rule knows ("poprawka nr 1, wniosek mniejszości nr 1"): still what the Sejm rejects
    m = re.fullmatch(r"(poprawk[ai]) (.+)", text, re.I) if senate else None
    if m:
        return t(SENATE[N_("Poprawka {0}") if m.group(1).lower() == "poprawka" else N_("Poprawki {0}")]).format(m.group(2))
    return text[:1].upper() + text[1:]
