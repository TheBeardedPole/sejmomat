Club logos.

**On the site** (`static/logos/<club id>.svg|png`, `sejmomat/clubs.py` LOGOS, the `club_logo` macro and
`SM.clubLogo`): made by `python tools/logos/make.py` from the sources in `src/`, named by club id. A logo with the
party's name beside its mark is cut down to the mark (`CROP` in make.py), then centred in a square; the site puts it on
a white rounded tile. Credited on the Metodologia page ("Skąd pochodzą dane"); keep that paragraph in step with this list.

| Club | Source | Licence |
| --- | --- | --- |
| KO | Commons, File:Logo_Koalicja_Obywatelska_2023.svg (the heart) | public domain, trademark |
| PiS | English Wikipedia, File:Logo_of_the_Law_and_Justice.svg | public domain, trademark |
| Lewica | Commons, File:Lewica_01.svg | public domain |
| Polska2050 | Commons, File:Pl2050.svg (the "2050" mark) | public domain |
| PSL-TD | Commons, File:Logo_of_the_Polish_People's_Party_(2019_color).svg (the clover) | CC BY-SA 3.0 PL, by Polskie Stronnictwo Ludowe: credit it |
| Konfederacja_KP | Commons, File:Confederation_of_the_Polish_Crown_logo.png (the coat of arms) | public domain |
| Razem | Commons, File:Razem.png | public domain, trademark |
| RozwojPlus | Commons, File:Rozwój_Plus_new_logo.png (the mark) | CC0 |
| Konfederacja | Sejm API, `clubs/Konfederacja/logo` (Commons has only a fair-use copy) | the Sejm's open API |
| Demokracja | Sejm API, `clubs/Demokracja/logo` (Commons has Kukiz'15's, not this one) | the Sejm's open API |
| Centrum | Sejm API, `clubs/Centrum/logo` (none on Commons) | the Sejm's open API |

Checked on 16 December 2026. The Sejm API's logos are about 60 px: replace them when a free, larger one appears.

**On the stream's cards** (`tools/live_overlay.py`, `club_logo`): a file here named after the club's id, e.g.
`PiS.png`, PNG with transparency, replaces the Sejm API's own (`clubs/{id}/logo`) where that one does not look right
on a card.

- `PiS.png`: "Logo of the Law and Justice.svg" from English Wikipedia
  (https://en.wikipedia.org/wiki/File:Logo_of_the_Law_and_Justice.svg), public domain
  (below the threshold of originality), a registered trademark of Prawo i Sprawiedliwość;
  rendered at 960 px by Wikimedia and scaled to 256 px. The Sejm API's version is a small
  JPEG whose white background shows as a box on the card.
