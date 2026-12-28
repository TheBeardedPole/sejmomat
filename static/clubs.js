// Clubs: names, colours and sides, as sejmomat/clubs.py has them. Written by python -m sejmomat.clubs:
// edit sejmomat/clubs.py, not this file. window.SM_CLUBS in the browser, module.exports in Node.
(function (root) {
  const C = {
  "INDEPENDENT": "niez.",
  "NO_CLUB": [
    "?",
    "niez."
  ],
  "COALITION": [
    "KO",
    "Lewica",
    "Polska2050",
    "Centrum",
    "PSL-TD",
    "Polska2050-TD"
  ],
  "ORDER": [
    "KO",
    "PiS",
    "RozwojPlus",
    "Polska2050",
    "PSL-TD",
    "Lewica",
    "Konfederacja",
    "Centrum",
    "Razem",
    "Demokracja",
    "Republikanie",
    "Konfederacja_KP",
    "Kukiz15"
  ],
  "LABEL": {
    "RozwojPlus": "Rozwój Plus",
    "Konfederacja_KP": "Konfederacja KP",
    "Polska2050": "Polska 2050",
    "Polska2050-TD": "Polska 2050-TD"
  },
  "SHORT": {
    "Polska2050": "Polska 2050",
    "Polska2050-TD": "Polska 2050",
    "PSL-TD": "PSL",
    "RozwojPlus": "Rozwój Plus",
    "Konfederacja_KP": "Konfederacja KP",
    "niez.": "niezrzeszeni",
    "(nieustalony)": "autor nieustalony"
  },
  "COLOURS": {
    "light": {
      "KO": "#eb6834",
      "PiS": "#2a78d6",
      "RozwojPlus": "#1baf7a",
      "Polska2050": "#eda100",
      "PSL-TD": "#008300",
      "Lewica": "#c2185b",
      "Konfederacja": "#4a3aa7",
      "Centrum": "#9e7bd8",
      "Razem": "#b03a8a",
      "Demokracja": "#4f8fb0",
      "Republikanie": "#1f4fa0",
      "Konfederacja_KP": "#7f6fd1",
      "Kukiz15": "#6e6e6e",
      "other": "#a3a3a3"
    },
    "dark": {
      "KO": "#f07a45",
      "PiS": "#4a90e8",
      "RozwojPlus": "#22c08a",
      "Polska2050": "#f2b01c",
      "PSL-TD": "#2aa52a",
      "Lewica": "#e0457f",
      "Konfederacja": "#8f84ee",
      "Centrum": "#b39af0",
      "Razem": "#d063aa",
      "Demokracja": "#79acc4",
      "Republikanie": "#5a86d8",
      "Konfederacja_KP": "#a99cf0",
      "Kukiz15": "#9a9a9a",
      "other": "#7d7d7d"
    }
  },
  "SAME_COLOUR": {
    "Polska2050-TD": "Polska2050",
    "PSL": "PSL-TD",
    "Nowa_Lewica": "Lewica"
  },
  "LOGOS": {
    "Centrum": {
      "file": "Centrum.png",
      "tile": [
        "dark"
      ]
    },
    "Demokracja": {
      "file": "Demokracja.png"
    },
    "KO": {
      "file": "KO.svg"
    },
    "Konfederacja": {
      "file": "Konfederacja.png"
    },
    "Konfederacja_KP": {
      "file": "Konfederacja_KP.png"
    },
    "Lewica": {
      "file": "Lewica.svg"
    },
    "PSL-TD": {
      "file": "PSL-TD.svg"
    },
    "PiS": {
      "file": "PiS.svg",
      "tile": [
        "dark"
      ]
    },
    "Polska2050": {
      "file": "Polska2050.svg"
    },
    "Razem": {
      "file": "Razem.png"
    },
    "RozwojPlus": {
      "file": "RozwojPlus.png",
      "tile": [
        "light"
      ]
    }
  }
};
  // a club id as readers see it: "RozwojPlus" -> "Rozwój Plus"
  C.label = (club) => C.LABEL[club] || club;
  C.short = (club) => C.SHORT[club] || club;
  C.isClub = (club) => !!club && !C.NO_CLUB.includes(club);
  // a club's page name, klub/<slug>.html ("niez." -> "niez")
  C.slug = (club) => club.replace(/[^\p{L}\p{N}_-]/gu, "") || "klub";
  // "coalition", "opposition", or null for independents and an unknown club
  C.side = (club) => !C.isClub(club) ? null : C.COALITION.includes(club) ? "coalition" : "opposition";
  // the id whose colour a club takes ("other" if none), and its CSS variable
  C.colourKey = (club) => { const c = C.SAME_COLOUR[club] || club; return c in C.COLOURS.light ? c : "other"; };
  C.colourVar = (club) => `var(--c-${C.colourKey(club)})`;
  // the sort key of ORDER, as sejmomat/clubs.py order(): [...ids].sort((a, b) => C.compare(a, b))
  C.compare = (a, b) => {
    const key = (c) => { const base = C.SAME_COLOUR[c] || c, i = C.ORDER.indexOf(base);
      return [C.NO_CLUB.includes(c) ? 1 : 0, i < 0 ? C.ORDER.length : i, base === c ? 0 : 1]; };
    const x = key(a), y = key(b);
    return x[0] - y[0] || x[1] - y[1] || x[2] - y[2] || (a < b ? -1 : a > b ? 1 : 0);
  };
  // a club's logo as a path under static/ ("logos/KO.svg"), or null; ids in SAME_COLOUR use their club's
  C.logo = (club) => { const n = C.LOGOS[club] || C.LOGOS[C.SAME_COLOUR[club]]; return n ? `logos/${n.file}` : null; };
  // its classes: "club-logo", plus "tile-dark" / "tile-light" for a theme whose page it needs a tile on
  C.logoClass = (club) => { const n = C.LOGOS[club] || C.LOGOS[C.SAME_COLOUR[club]] || {};
    return ["club-logo", ...(n.tile || []).map((t) => `tile-${t}`)].join(" "); };
  if (typeof module !== "undefined" && module.exports) module.exports = C;
  else root.SM_CLUBS = C;
})(typeof window !== "undefined" ? window : globalThis);
