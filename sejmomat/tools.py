"""The tools and games, as the entry page (narzedzia.html, templates/tools.html) and the shared tool bar
(templates/_tools.html) list them: grouped by what the reader wants to do, the same groups as the header's
"Narzędzia" menu (templates/_header.html; series ux/wybory/sejmomat-narzedzia-ux.json, step "wejscie":
groups by purpose). Labels and sentences are Polish msgids, translated in the templates."""
from .i18n import N_
from .wrapped import YEARS as WRAPPED

# the groups, in order: (key, heading, one sentence on what they are for)
GROUPS = [
    ("check", N_("Sprawdź"), N_("Porównaj siebie i głosowania z tym, jak naprawdę głosował Sejm.")),
    ("simulate", N_("Symuluj"), N_("Zmień głosy na sali i zobacz, jaki byłby wynik.")),
    ("play", N_("Zagraj"), N_("Gry i zabawy na prawdziwych danych Sejmu.")),
    ("share", N_("Udostępnij"), N_("Gotowe grafiki z danych Sejmu do pobrania i wysłania.")),
]

# each tool: key, group, address ("#grafiki": the share window; "sejmdle/": from the site's root, not the
# language's; an https address: kept outside this site), label, short label (the bar), one sentence, icon,
# whether the shared bar lists it, a note shown on the entry page
TOOLS = [
    {"key": "kompas", "group": "check", "href": "kompas.html", "label": N_("Kompas sejmowy"), "short": N_("Kompas"),
     "about": N_("Zagłosuj tak jak posłowie w prawdziwych głosowaniach tej kadencji i sprawdź, przy kim usiądziesz w sali Sejmu."),
     "icon": "compass", "bar": True},
    {"key": "porownaj", "group": "check", "href": "porownaj-glosowania.html", "label": N_("Porównaj głosowania"), "short": N_("Porównaj"),
     "about": N_("Dwa głosowania obok siebie: kto zagłosował tak samo, a kto inaczej."),
     "icon": "compare", "bar": True},
    {"key": "na-zywo", "group": "check", "href": "glosowanie-na-zywo.html", "label": N_("Głosowanie na żywo"), "short": N_("Na żywo"),
     "about": N_("Wynik głosowania i głosy klubów, gdy tylko Sejm je opublikuje."),
     "icon": "live", "bar": False},
    {"key": "gdyby", "group": "simulate", "href": "gdyby-wszyscy-byli.html", "label": N_("Co gdyby?"), "short": N_("Co gdyby?"),
     "about": N_("Dodaj nieobecnych albo zmień głosy na sali i sprawdź, czy wynik głosowania byłby inny."),
     "icon": "whatif", "bar": True},
    {"key": "przewiduj", "group": "simulate", "href": "przewiduj.html", "label": N_("Przewiduj głosowanie"), "short": N_("Przewiduj"),
     "about": N_("Ustaw kluby i posłów na sali przed głosowaniem, a potem porównaj swój typ z wynikiem."),
     "icon": "predict", "bar": True},
    {"key": "sejmdle", "group": "play", "href": "sejmdle/", "label": "Sejmdle", "short": "Sejmdle", "name": True,
     "about": N_("Codzienne gry o Sejmie: nowy zestaw każdego dnia, ten sam dla wszystkich."),
     "icon": "games", "bar": True},
    {"key": "tierlista", "group": "play", "href": "tierlista.html", "label": N_("Tier lista posłów"), "short": N_("Tier lista"),
     "about": N_("Ułóż własną tier listę posłów i pobierz grafikę."),
     "icon": "tiers", "bar": True},
    {"key": "liga", "group": "play", "href": "https://sejmomat.pl/liga.html", "label": N_("Sejmowa liga"), "short": N_("Liga"),
     "about": N_("Dziesięciu posłów na sześciu pozycjach; punkty za głosowania i wystąpienia na posiedzeniu."),
     "note": N_("Gra wymaga konta i serwera, więc działa tylko na sejmomat.pl."),
     "icon": "league", "bar": True},
    {"key": "wrapped", "group": "share", "href": f"wrapped/{WRAPPED[-1]}.html", "label": f"Sejmomat Wrapped {WRAPPED[-1]}", "short": "Wrapped",
     "name": True, "about": N_("Rok w Sejmie na kartach do pobrania: ustawy, weta, mównica i rok wybranego posła."),
     "icon": "wrapped", "bar": False},
    {"key": "grafiki", "group": "share", "href": "#grafiki", "label": N_("Grafiki do udostępnienia"), "short": N_("Grafiki"),
     "about": N_("Dzień głosowań, poseł albo klub, dwóch posłów lub dwa kluby obok siebie."),
     "icon": "image", "bar": True},
]

# the icons: the inside of a 24x24 SVG drawn with a stroke (static/style.css .tool-ico)
ICONS = {
    "compass": '<circle cx="12" cy="12" r="9"/><path d="m15.5 8.5-2.2 4.8-4.8 2.2 2.2-4.8z"/>',
    "compare": '<path d="M4 8h15l-3.5-3.5M20 16H5l3.5 3.5"/>',
    "live": '<circle cx="12" cy="12" r="2.6"/><path d="M7 7a7 7 0 0 0 0 10M17 7a7 7 0 0 1 0 10"/>',
    "whatif": '<path d="M3 19a9 9 0 0 1 18 0"/><path d="M7.5 19a4.5 4.5 0 0 1 9 0"/><path d="M12 3.5v3"/>',
    "predict": '<path d="M3 19a9 9 0 0 1 18 0"/><path d="M12 19v-8"/><path d="m8.8 13.8 3.2-3.2 3.2 3.2"/>',
    "games": '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
    "tiers": '<path d="M4 6h3M4 12h3M4 18h3M10 6h10M10 12h7M10 18h4"/>',
    "league": '<path d="M8 4h8v5a4 4 0 0 1-8 0z"/><path d="M8 6H5.5a2.5 2.5 0 0 0 2.6 3.8M16 6h2.5a2.5 2.5 0 0 1-2.6 3.8M12 13v4M8.5 20h7"/>',
    "wrapped": '<rect x="6" y="3" width="12" height="18" rx="2"/><path d="M9.5 16v-3M12 16V8M14.5 16v-5"/>',
    "image": '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="m21 16-5-5-8 8"/>',
}


def by_key(key):
    """The tool with this key."""
    return next(t for t in TOOLS if t["key"] == key)
