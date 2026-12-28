# Working notes for Claude Code

Project notes for an AI assistant (or anyone) picking up work on Sejmomat.
README.md describes how the site works; this file is about how to work on
it and where things stand. Keep it free of personal data.

## How to work here

- **`main` is production.** A push to `main` touching `static/**` or
  `games/**` goes live within a minute ("Szybka publikacja"). Templates,
  Python and data go live only after a rebuild:
  `gh workflow run update.yml -f fetch=false` (about 10 minutes; a change
  to every MP or club page means a larger upload). For a large change of
  look add `-f maintenance=true`: during the upload every page shows
  `static/konserwacja.html` with a 503 (`build.MAINTENANCE`), the API, data
  and accounts stay open, and the notice goes away even if the upload
  fails (by hand: delete `.konserwacja` from `public_html`). Work on a branch and
  ask the owner before pushing to `main` or starting a rebuild.
- **Workflow files need a special login.** GitHub refuses pushes that
  change `.github/workflows/` unless the `gh` login has the `workflow`
  scope (`gh auth refresh -h github.com -s workflow`). Keep workflow edits
  in their own commit so the rest can be pushed regardless.
- **Local build:** a virtualenv with `requirements.txt`, then
  `python -m sejmomat build` (about a minute; writes `site/`). Serve
  `site/` with `python -m http.server` to look at it. CI runs Python 3.12.
- **Checking changes:** `tests/` runs on every pull request (`.github/workflows/tests.yml`): `python -m pytest -q`,
  `node --test tests/*.test.js` and the type check below; a second job builds the whole site and runs
  `tools/check_site.py` (every href, src and srcset on every page points at a file the build wrote),
  `tools/check_data.py` (every vote's totals match its ballots and account for ~460 seats; sittings, votes and MPs
  consistent) and `tools/check_pages.js` (a page of every kind, and the home and an MP page in each look and the dark
  theme, opened in headless Chrome: no script error, no file of the site's own missing; other hosts cut off; then a share
  link of each kind, which the page must show as the link holds it).
  A pull request touching only what the build never reads (notes, tests, `server/`, the stream's and VPS's tools;
  `tools/ci_scope.py`, which errs towards building) skips that build and passes; pushes to `main` always build.
  update.yml also runs `check_data.py --against` the published site before uploading: nothing readers see may
  disappear, MPs in office move by at most 3, no club by more than 5. A real large change (a club splitting) goes up
  with a manual run with "skip_data_check". The VPS pipeline (`tools/vps/site.sh`) runs the same check before its lasting copy;
  a failed commit is not rebuilt until the next one, and `touch /var/lib/sejmomat/site/skip-data-check` skips the
  comparison once. Jobs that check out
  only part of the repository (social, social-video, assets, update's check) are run that way by
  `tests/test_workflows.py`: only their paths, no installed packages, no network; a new `python3 -m sejmomat.…` command
  in such a job must be added to its COMMANDS. `tests/test_server.py` runs `server/*.php` in PHP's built-in server against a
  temporary site (the league's test login, mail to a closed port): Kompas kept only with consent, account deletion,
  same-site JSON for changes, squad rules, speedrun timing and claims, AI request limits; skipped without `php`. Every
  server test runs twice, with readers' data in JSON files and in a database (SQLite standing in for MySQL). Beyond them, what worked: Node scripts that `require()`
  `games/sejmdle/sejmdle.js` (its logic is exported for Node) to check puzzles against `api/v1/games.json`; headless
  Chromium (puppeteer-core) against the local `site/` for pages, comparing what a page shows with figures computed
  from the build; and for a change that should not change the site (moving code), a build before and after compared
  file by file (`diff -rq`).
- **The build** (`sejmomat/build.py`): `build_context()` gathers everything the pages are made from, one function per
  stage (`_mp_rows`, `_bill_rows`, `_speech_context`, `_agendas`, `_waiting`, `_absence_context`, `_predict`, …);
  `_pages()` lists the pages and `run()` writes them, then the data files the scripts load (`_write_data_files`, each
  through `_write_json`: compact UTF-8 unless told otherwise) and the hosting's `.htaccess` files. Several stages add fields to rows made earlier (bills' tags, MPs'
  speech figures and presence), so their order matters.
- **Clubs** (names, short names, colours, the coalition, which ids have no club): `sejmomat/clubs.py`. After
  changing it run `python -m sejmomat.clubs`, which rewrites `static/clubs.js` (window.SM_CLUBS, also for Node)
  and the `--c-<id>` colours block in `static/style.css`; commit both (`tests/test_clubs.py` checks). Every club name
  shown on a page carries its logo: in templates through `club_link` / `club_names` (`_macros.html`), in scripts through
  `SM.clubName` (or `SM.clubLogo` before a name the script writes itself); only text that cannot hold a picture (titles,
  `<option>`, attributes, canvas) has the name alone. Logos stand on the page by themselves, 1.4em, sized to the text;
  one that does not stand out from a theme's page gets a tile in that theme only (`tile-dark` / `tile-light`). Logos:
  squares made by `python tools/logos/make.py` from `tools/logos/src/` into `static/logos/` (cropped to the mark, white
  background removed, contrast measured), listed with their tiles in `static/logos/index.json`, read as `clubs.LOGOS`;
  Kukiz'15 and Republikanie have none (the API's logo is empty); sources and licences in `tools/logos/README.md`, credited on Metodologia. The stream keeps its own Lewica red and Razem purple
  (`tools/live_overlay.py` STREAM_COLOURS).
- **Votes** (codes, labels, whether a vote passed, how its result is worded): `sejmomat/votes.py`; the browser's
  copy of the rule is `static/votes.js` (window.SM_VOTES, also for Node), written by hand and checked against the
  Python on every vote by `tests/test_votes.py`. Links to vote pages go through `vote_url(v, root)`.
- **Styles** live in `static/style.css` (header: `header.css`; the reader's look: `klasyczny.css`, `neon.css`, which
  load after it), not in `<style>` blocks in templates: the blocks were moved there in December 2026, a section per
  feature at the end of the file. A rule there that must hold over a look's general rule (such as `.btn2`) needs a
  more specific selector (the tier list's `.tl .tl-small`). The small pill buttons of those sections share one rule
  at the top of the moved part; add a new one to its selector list and set only its size and colours.
- **Browser script helpers** (`static/sm.js`, window.SM, also for Node): `el` (children one by one or in arrays;
  null, undefined, false and "" left out, 0 kept), `json`, `fold` (search text), `plural`, `fill` ("{n}" places),
  `count`. Use them rather than a copy in the script. `// @ts-check` with JSDoc; `tsconfig.json` lists the checked
  files and `types/globals.d.ts` the shared globals; CI runs `npx -p typescript@5 tsc -p .` (`tests/sm.test.js`).
- **Share links** (Kompas `#k=`, tier list `#t=`, Przewiduj `#p=`, two votes `?a=&b=&fa=`): read and written only by
  `static/links.js` (window.SM_LINKS), its form pinned by fixed examples in `tests/links.test.js`; short addresses
  (`/kompas`, `/3242`) in `build.htaccess()`, `tests/test_links.py`. A link shared once must keep opening the same way.
- **Data fetches:** `python -m sejmomat fetch` (CI does it on sitting
  days). Large one-off downloads are run locally, not in CI, and the
  resulting `data/` is committed.
- **The Sejm's data goes through `sejmomat/store.py`** (stages 2 and 3 of `docs/dane.md`, December 2026), both ways:
  everything `fetch` downloads (MPs, clubs, committees, votes, prints and their texts, acts, passed acts, transcripts,
  committee meetings, agendas, questions, processes, vetoes, earlier terms, RCL, consultations) is read and written by
  its functions, never by a path in `data/`; new code does the same, adding a function there if it needs one. It uses
  the files, or the SQLite database that `SEJMOMAT_DB` names (next point). What we write or collected by hand
  (`data/ai/`, Kompas, tags, parties, interests, seating, schools, survey, election, geo, districts, social) is read
  where it is used. The stream (`tools/livestream.py`, `tools/live_ai.py`) reads the Sejm's data through it too (21
  December 2026: a replay with the database gave the same picture as with the files, `tests/test_stream_store.py`); the
  VPS's stream still reads the files, as nothing keeps a database fresh there during a sitting until the switch (stage 5).
- **The database** (stage 3 of `docs/dane.md`, first part, 18 December 2026; not used by the live site yet):
  `python tools/import_json.py cache/sejmomat.db` moves the fetched data from `data/` into a new SQLite file (20 s,
  1.1 GB) and gives it that name only after counting every kind and writing every file back to compare; `--check`
  compares an existing one again; `tools/export_json.py` writes it back as files. Tables: `sejmomat/schema.sql`; SQL
  only in `sejmomat/database.py`. A field the schema does not know, or a link to an MP, club or sitting not there, stops
  the write; a database not marked complete is refused. `SEJMOMAT_DB=cache/sejmomat.db python -m sejmomat build` gives
  the same site as the files (37,950 files compared, only the build time differed), as fast. A new kind of fetched data
  needs a table, its functions in both modules and a line in the import's count. With `SEJMOMAT_DB` set, `fetch`
  writes there instead of the files: each list, sitting, transcript day and print in a transaction of its own, unchanged
  ones left alone (`meta` "changed": when the data last did). Tests on made-up data: `tests/test_database.py`, and
  `tests/test_fetch.py`, which runs one fetch into each and compares.
- **Fetching a period** (`sejmomat/period.py`): `python -m sejmomat fetch --sittings 68-71,73`, or `--since DAY --until
  DAY`, with `--only votes,prints,speeches,committees,questions,acts,vetoes` for some kinds; the rest stays as stored.
  Plain `fetch` is unchanged. With `SEJMOMAT_DB` naming a file that does not exist it starts a small database (the last 2
  sittings), which only the fetch opens. The database also keeps the Sejm's own records whole (tables `raw`, `raw_field`;
  `database.raw(con, "vote", "72/130")`), and the fetch ends by naming fields the Sejm has added. A period also fetches
  again what has no original record yet. Changing `schema.sql` means raising its version and `database.VERSION`; the
  VPS's parallel database is then made again from the files, without the old originals. Tests: `tests/test_period.py`.
- **What the Sejm changes later** (20 December 2026; tests `tests/test_changed.py`): `fetch` compares every stored print
  with the Sejm's list of prints (one request) and reads again those whose record or `changeDate` moved, its files
  downloaded anew; the date is kept in the print's record (prints stored before have none, and count from
  `fetch.FIRST_PRINTS`). A scan OCR reads nearly the same (`SAME_SCAN`) keeps its stored text, as each reading brings its
  own misprints. A process's `changeDate` does not move when a stage is added (a committee's first reading, the
  President's signature), so open ones and those closed within `processes.SETTLED` days are fetched every time (573
  requests; with the prints' step, under 2 minutes). Government bills without an RCL number are asked again as long, and
  a print once noted as missing is dropped from that list when the Sejm lists it. Not noticed: a scan corrected by a
  few words. A letter that comes in ("Wpłynęło stanowisko rządu") does not move a bill on the frozen bills page
  (`pending.LETTERS`): until this it put 47 bills in the wrong place, 42 of them held in committee.
- **Full-text search** (21 December 2026; `sejmomat/search.py`, tests `tests/test_search.py`): in the database only, the
  speeches and the prints' texts indexed by every dictionary form of each word (Morfeusz, as the word clouds; a word it
  does not know as written), in FTS5 tables holding only those words (`speech_search`, `print_search`, rowid = the
  speech's or the print text's), kept in step by `database.write_speech_day` and `write_print_text`; the import's check
  compares their counts. `SEJMOMAT_DB=… python -m sejmomat szukaj szpital [--druki] [--posel ID] [--od D] [--do D]
  [--kto]`, or `store.search`. Not on the site yet.
- **The sample** (stage 4 of `docs/dane.md`, first part, 23 December 2026; `tests/sample/`): sittings 71 and 72 whole
  (votes, transcripts, the prints and processes they name, that fortnight's committee meetings and questions), the
  votes the Kompas asks about from other sittings, the small lists whole; 7 MB, made by `python tools/sample_data.py`
  (from the files or the database), never edited by hand. `SEJMOMAT_DATA=tests/sample/data python -m sejmomat build`
  builds the site from it in about 15 s; the test job does so and runs `check_site.py` and `check_data.py` on it. The
  data layer reads the fetched files from `SEJMOMAT_DATA` (default `data/`); what is kept by hand always from `data/`.
  `_sample.json` marks it (`store.is_sample()`): a Kompas question whose vote it lacks is left out rather than stopping
  the build, and `check_data.py` allows gaps between sittings. Tests needing the Sejm's data read `SAMPLE`
  (`tests/conftest.py`), `SEJMOMAT_DATA=data pytest` the whole term. Remake it when a test or the build asks
  (`tests/test_sample.py`: every main Kompas question's vote). The pull requests' site job still builds the whole term
  until the VPS checks them with the real data (the second part).
- **Pull requests checked with the real data** (stage 4, second part, 23 December 2026; `tools/vps/pr-check.sh`, set up
  by `tools/vps/pr-setup.sh`, tests `tests/test_pr_check.py`): every 10 minutes on the VPS (`sejmomat-pr.timer`, under
  `site.sh`'s lock, idle priority, never while the stream is on air: a check under way stops and is done again after
  it), each open pull request's new head, merged with main, is built from the whole term in `/var/lib/sejmomat/pr/repo`
  and checked by `tools/vps/checks.sh` (the pull request's own copy): `check_site.py`, `check_data.py --against` the
  published site, `tests/test_votes.py` on every vote, `check_pages.js` in Chrome's headless build (`tools/vps/chrome-setup.sh`: Ubuntu's chromium is a snap, which the
  `sejmomat` user may not run). The result is the status "site
  (real data)" on the head commit (token: `/etc/sejmomat-github-status.env`, root's, given to nothing the pull request
  runs); logs in `/var/lib/sejmomat/pr/logs/`. Only branches of this repository by its owner, members or collaborators
  are built (it runs their code); others get a "Not built" status. A pull request touching nothing the build reads
  (`tools/ci_scope.py`) passes at once; `pr-check.sh 64` builds one by hand. It builds from the data files on main
  until the switch (the VPS's database is fetched only after the stream, so it trails the published site);
  `PR_CHECK_DB` names a database. `site.sh` runs the same `checks.sh` before it uploads.
- **What the fetch changed** (stage 5 of `docs/dane.md`, its history; 23 December 2026; tests `tests/test_history.py`):
  every write of the fetch through `store` (a list, a sitting's votes, a transcript day, a print, an act) keeps, in the
  table `history`, each entry it changed or removed as it was (an MP, a vote, a question, a statement; lists of records
  split by their ids, long lists inside them too, `database._split`), and each one it added; a unit not held before is
  one row. `store.as_of(kind, key, entry, moment)` reads an entry as it was; `SEJMOMAT_DB=… python -m sejmomat zmiany
  [--od …] [--do …]` lists what changed (default the last 24 h), with the fields of each record that did. The import
  from the files writes none; times to the microsecond. The parallel run writes `changes.txt` after each fetch, its
  first line in `history.log`. On real data (23 December): a fetch of sitting 72 changed 18 entries (written
  questions answered: `late`, `sent`), 5 KB kept; the fetch's own work barely grew. Not yet: the daily report on
  Discord (with `site.sh`, at the switch).
- **Backups** (stage 5 of `docs/dane.md`; 23 December 2026; `tools/vps/backup.sh`, `restore-test.sh`, set up by
  `backup-setup.sh`, tests `tests/test_backup.py`): once a day from 0:00 UTC, never on air, under `site.sh`'s lock, the
  database (until the switch the parallel run's) is copied (`sqlite3 .backup`, `quick_check`), compressed (zstd) and sent
  with the site's SSH login to `domains/sejmomat.pl/backup/` on the hosting (outside `public_html`; the upload's
  `--delete` never reaches it), the last 7 days and the first of each month for 12 months kept, at most
  `BACKUP_LIMIT_MB` (3500). Once a week the latest is downloaded, checked whole (`integrity_check`), and the site built
  from it in a checkout of main and checked (`check_site.py`, `check_data.py`; `--against` the published site only from
  the switch, `RESTORE_AGAINST`). Failures, and each week's test, go to `/var/lib/sejmomat/reports/`; the Discord bot
  posts each file there to #bot-log once (`tools/discord/reports.py`, every 5 minutes) and moves it to `sent/`.
  `check_data.py` reads the votes through the data layer, so it checks a build from the database too.
- **The database's parallel run** (`tools/vps/baza.sh`, 18 December 2026; installed by `tools/vps/baza-setup.sh` into
  `/opt/sejmomat-baza`): on the VPS, 20 minutes after each broadcast ends and once a night (2:00-6:00 UTC) around
  sittings, it fetches into `/var/lib/sejmomat/baza/sejmomat.db` and compares that with the files on `main`
  (`compare_db.py`). It never works while the stream's ffmpeg runs, and stops at once if it starts. Nothing is uploaded or
  pushed. Results: `last.txt`, `history.log` there; "LOOK INTO" marks a difference that was there the run before too.
  It uses the site job's checkout, so `sejmomat-site.timer` and `sejmomat-baza.timer` are never on together.
  Tests: `tests/test_baza.py`.

## Two looks (28 December 2026)

- The new look (pull request 70) is the default, at the site's usual addresses. The previous one is kept whole under
  `stary/` (English: `stary/en/`): `templates/stary/`, `static/stary/`, `sejmomat/stary.py`, rendered by the same
  `build.run()` from the same context. It shares `static/foto/`, `logos/`, `vendor/`, the favicons, `komunikat.json` and
  `wsparcie.json`; its scripts, styles and fonts are its own. Only pages it has a template for exist there; elsewhere the
  switch leads to its home page. It is noindex, out of the sitemap and of Pagefind.
- The switch: "Wygląd" menu, "Wersja" (Nowa / Poprzednia), localStorage `sejmomat-wyglad` = `stary`. A script at the top
  of each look's `<head>` moves the reader to the same page in the look they chose (query and #… kept); a link to
  `stary/` opened by a reader who did not choose it leads to the new look.
- A change to the data or to a figure must fit both sets of templates (a renamed context key breaks the old ones: the
  sample build shows it). New features need only the new look. `python -m sejmomat.clubs` writes both looks' files.
  Tests: `tests/test_stary.py`; `tools/check_pages.js` opens the old pages and tries the switch both ways.
- **Removing the old look** (the owner means to phase it out): delete `templates/stary/`, `static/stary/`,
  `sejmomat/stary.py`, `tests/test_stary.py` and what mentions `stary`, `old_look`, `new_look` or `sejmomat-wyglad` in
  `build.py`, `clubs.py`, `templates/base.html`, `_header.html`, `static/header.js`, `header.css`, `tools/check_pages.js`
  and `tests/test_clubs.py`; add to `build.htaccess()` a redirect from `/stary/…` to the same address without it, for saved
  links. It frees about 1.3 GB and 24,000 files.
- **Statistics by year** (`statystyki/2025.html`, in both looks; `stats.compute` "years", `stats.year_rows`, tests
  `tests/test_stats_years.py`): a page per calendar year, counted from that year's votes alone, with the clubs that voted
  then (today's clubs only on the term's page); data in `dane/statystyki-<year>.json`, `api/v1/statystyki/<year>/`. The
  MPs' professions, education and age are only on the term's page. The term's page counts the votes of 2023 in the first
  half of 2024; the years' pages do not.

- **Sejmomat Wrapped** (`wrapped/2026.html`, short address `/wrapped`, new look only; `sejmomat/wrapped.py`,
  `templates/wrapped.html`, `static/wrapped.js`, tests `tests/test_wrapped.py`): a year as cards (votes, laws, the closest,
  vetoes, the rostrum, words, presence, votes against the club, questions, who with whom, club changes) and a card for any
  MP of the year (`?posel=<id>`, from `dane/wrapped-<year>.json`; linked from MP pages). Each card is also a 1080x1350 PNG
  drawn in the browser from the card's own text. Everything is counted, nothing picked by hand or written by a model: "most
  important" laws are those with most speeches in the chamber. `wrapped.YEARS` lists the years with a page (add 2027
  there and in the Narzędzia menu, `templates/_header.html`); the home page links it in December and January. An MP's headline is the figure where most MPs are below them.

## The new look (December 2026), in Polish

Notes on the frontend made in a fork and merged as the official one. The screens were chosen in `/ux` series;
`ux/wybory/…` and `ux/makiety/…` named here and in code comments are kept in that fork, not in this repository.

### Wspólna rama nowego wyglądu (etap 2, grudzień 2026)

- Tokeny „Błękit” (jasny i ciemny) na górze `static/style.css`; fonty Lato (interfejs, liczby) i Brygada 1918
  (nagłówki, teksty prawne) z `static/fonts/` (licencje OFL obok), `@font-face` w `static/frame.css`.
- Style Klasyczny i Neon są tylko w poprzednim wyglądzie (`stary/`, niżej „Two looks”); nowy ich nie ma. Notatki niżej
  o Klasycznym, Neonie i `sejmomat-style` dotyczą więc plików w `templates/stary/` i `static/stary/`.
- Układy: `data-uklad` na `<html>` = `sala` (domyślny) | `dziennik` | `pulpit`, wybór w menu „Wygląd”
  (`static/header.js`, localStorage `sejmomat-uklad`), ustawiany w `<head>` przed rysowaniem strony.
  Regiony w `templates/base.html`: bloki `axis` (oś dziennika, lista pulpitu), `content`, `side` (kolumna sali,
  margines dziennika); strona bez nich jest jedną kolumną. Reguły w `static/frame.css`. W pulpicie od 1180px
  nagłówek jest szyną po lewej.
- Nagłówek: jedna pozycja „Narzędzia” (grupy: Sprawdź, Symuluj, Zagraj, Udostępnij; Grafiki i Sejmdle już nie jako
  osobne przyciski), miejsce „Twoi posłowie” (localStorage `sejmomat-moi-poslowie`: lista `{id, name, club}`,
  zapisuje ją etap 3), szuflada poniżej 1180px (było 1600px). Telefon (do 640px): dolne zakładki
  (`templates/_tabbar.html`: Sejm dziś, Głosowania, Posłowie, Szukaj, Więcej) i nazwa działu w nagłówku.
- Stopka w czterech kolumnach z paskiem celu wsparcia (`static/app.js` z `static/wsparcie.json`); okienko
  wsparcia nie wyskakuje już samo (zostało `#wesprzyj`), pigułka „Wesprzyj” usunięta; zgoda jednym zdaniem na
  dole strony.
- Komponenty (`templates/_frame.html`, import `with context`): `vote_figure` (koło za, krzyżyk przeciw, trójkąt
  wstrzymał się, kropka nie głosował; w kolorze klubu), `figure_legend`, `result_bar` (pasek z kreską progu
  z `majorityVotes` i zdaniem o większości; `mini=true` do list), `vote_table` (wąska kolumna klubu, potem
  za / wstrzymało się / przeciw / nieobecni ze znakami). Filtr `short_name` (`sejmomat/short_names.py`: nasze
  krótkie nazwy rodzajów głosowań, po angielsku zostaje temat z API). Sala: miejsca jako koła, opcja `figures`
  w `SejmHall.draw` (`static/hall.js`). Wszystko naraz na stronie `wzornik.html` (noindex, poza mapą strony).

- **Po krytyce UX z 24 grudnia 2026**: okno szukania otwiera kliknięcie, Enter albo
  pierwsza litera w polu, nigdy sam fokus (oddany po zamknięciu otwierałby je od nowa). Pasek zgody pokazuje się sam tylko
  na stronach z `[data-yt]` albo przy włączonej analityce, na telefonie nad dolnymi zakładkami. Legendy figur: za, przeciw,
  wstrzymał się, nie głosował, w neutralnym kolorze; kreska paska wyniku ma podpis „próg głosów „za””. Poniżej 1000px
  `static/votehall.js` przenosi salę do `[data-hall-slot]` (przed tabele). Lista posłów na telefonie: nazwisko, klub i jedna
  miara (`#mp-measure`, `data-measure`; nowa kolumna wymaga dopisania w `static/frame.css` i `mps.html`). „Opuścili salę”
  jest oznaczone jako nasze wyliczenie. Szukanie bez prawdziwego trafienia mówi „Nie ma wyników… Podobne zapisy”.

- **WCAG 2.2 AA**: `tools/check_a11y.js` (axe-core w Chrome, strona każdego rodzaju i wszystkie gry: komputer, ciemny motyw, telefon, 320 px, rozwinięte zakładki i listy)
  uruchamiany ręcznie na zbudowanej stronie; nie jest częścią workflow. Odnośnik w zdaniu
  odróżnia grubość pisma, nie podkreślenie (decyzja usera): nowe miejsce z odnośnikiem w tekście dopisz do reguły na końcu
  `static/frame.css`. `SM.el` ustawia klucze z myślnikiem (`aria-label`) jako atrybuty. Kafel „skuteczność” klubu nie podaje
  miejsca w rankingu, bo skuteczność z natury faworyzuje większość rządzącą.

- **Sejmplayer** (grudzień 2026, wybory `ux/wybory/sejmomat-sejmplayer-ux.json`): strona na dzień posiedzenia
  `sejmplayer/<posiedzenie>-<data>.html` (`sejmomat/player.py`, `templates/sejmplayer.html`, `static/sejmplayer.js`, style
  w sekcji „Sejmplayer” na końcu `static/style.css`), bez nagłówka i stopki strony, zawsze ciemna. Trzy kolumny: przebieg
  debaty (sprawozdawca, stanowiska klubów, pytania i dyskusja, rząd), wideo z paskiem wystąpień, mówcą (jak głosował
  w głosowaniu rozstrzygającym punkt, gwiazdka „Twoi posłowie”) i punktem z wynikiem, transkrypcja jako dziennik
  (cała bieżąca wypowiedź podświetlona, „mniej więcej X z Y”, podążanie, szukanie, A−/A+ w `sejmomat-sejmplayer-pismo`,
  cytat z linkiem do chwili). Adres: `?p=<punkt>` / `?n=<wypowiedź>` i `&t=<sekundy>` (`SM_LINKS.player`). Telefon:
  wideo u góry i zakładki Tekst / Kontekst / Wystąpienia. Wejścia: przycisk „Sejmplayer” przy „Nagranie debaty”, ikonka
  przy mówcy w „Porządku obrad”, „Obejrzyj debatę w Sejmplayerze” na stronie ustawy, „w Sejmplayerze” przy wystąpieniach.
  Strony są poza mapą strony.
  Runda 3 (24 XII 2026, `ux/wybory/sejmomat-sejmplayer-okno-ux.json`): dwie kolumny, lista wystąpień (zdjęcia, długość)
  otwiera się nad transkrypcją z przycisku „Wystąpienia”; tytuł w pasku w dwóch liniach, bez strzałek; pod wideo
  poprzedni i następny mówca, ±15 s, szybkość (`sejmomat-sejmplayer-tempo`); Punkt / Wynik / Druki w zakładkach; całość bez
  przewijania (poniżej 880 px wysokości karta mówcy w dwóch liniach). Polubienia wypowiedzi (serce) tylko w
  przeglądarce (`sejmomat-polubione`), z listą polubionych także z innych debat.
  Runda 2 (24 XII 2026, `ux/wybory/sejmomat-sejmplayer-ux2.json`, po uwadze „nie ma takiego przycisku”): przy punkcie
  kafelek „Oglądaj z tekstem” z paskiem wystąpień w kolorach klubów (`player.segments`, `pd.segments[n]`), obok mały
  link „odtwórz tutaj” (odtwarzanie w stronie); w „Porządku obrad” nazwisko otwiera Sejmplayer od wypowiedzi, obok
  „stenogram ↗”; w menu Posiedzenia wyróżnione „Oglądaj obrady z tekstem” → `sejmplayer/index.html` (przekierowanie na
  ostatni dzień); na stronie ustawy „Oglądaj debatę z tekstem”. W odtwarzaczu: tytuł punktu otwiera listę punktów dnia,
  strzałki ‹ ›, punkty zmieniają się w stronie (adres `?p=` za nimi), duży przycisk „Odtwórz debatę” z tym, od kogo
  zacznie, a po końcu debaty karta z następnym punktem, który rusza sam po 8 s, chyba że „Zostań tutaj”.

- **Obsługa głosem** (24 XII 2026): `static/voice.js` (`SM_VOICE`: czytanie, słuchanie, zgoda, panel, dźwięki),
  `static/voice-words.js` (`SM_WORDS`: polecenia, krok Kompasu, odmiana nazwisk, numery; czyste funkcje, `tests/voice-words.test.js`).
  Używają jej Kompas (`talk` w `static/kompas.js`) i okno szukania (`static/palette.js`). Zasady: mikrofon tylko po uruchomieniu przez
  czytelnika i zgodzie (`sejmomat-glos`, wersja `CONSENT`, osobno dla szukania i Kompasu, bo odpowiedzi zdradzają poglądy); strona nie słucha,
  gdy mówi; niepewne rozpoznanie = pytanie, nigdy zapis; zapisaną odpowiedź zmienia dopiero „zmień”; głosy klubów dopiero po
  odpowiedzi; szukanie otwiera stronę dopiero po „tak”. Uruchamianie bez celowania: „Obsługa głosem” zaraz po „Przejdź do treści”
  i Ctrl+Shift+Enter. Fokus zostaje na przycisku panelu, a `role=status` mówi tylko wtedy, gdy strona nie czyta na głos (bez dublowania
  z czytnikiem ekranu). Rozpoznawanie na urządzeniu ma pierwszeństwo (`SpeechRecognition.available/install`, `processLocally`): Chrome
  na komputerze od 139 (polski jest na liście), Firefox na komputerze od 160 tylko tak (polski niepotwierdzony, pytamy przeglądarkę); Safari i Chrome
  na Androidzie nie mają tego API, nagranie może iść do dostawcy. Gdy zgoda dotyczy tylko urządzenia, nie używamy głosów
  czytających przez internet. Sprawdzenie z podstawionym rozpoznawaniem: `NODE_PATH=… node tools/check_voice.js site`; prawdziwego
  mikrofonu nie sprawdza nic.

### Profil posła, runda 2 (24 grudnia 2026; seria `ux/wybory/sejmomat-posel2-ux.json`, makieta `ux/makiety/posel2/`)

- `templates/mp.html`: zdanie i jedna linia faktów w nagłówku (`.mp-line`), jedna karta czterech liczb (`.mp-strip`,
  mediany słowami), akcje jako okrągłe ikony (`.mp-icons`, makra `follow(icon=true)`, `cite(icon=true)`), przewijany
  pasek zakładek, aktywność w dwóch kolumnach, pasek na posiedzenie (figury po rozwinięciu), szara sala z kartą
  „Posłowie z okręgu”, mała sala pod liczbami na telefonie.
- Szukanie „Jak głosowała…” (`static/mpsearch.js`): pole szuka tylko wśród głosowań istotnych (definicja jak w zestawie
  Kompasu „Dla bezrobotnych”), pięć filtrów (wszystkie, wbrew klubowi, opuszczone, przeciw, wstrzymała się) po wszystkich.
  Dane: wspólny indeks głosowań i plik na posła (ciąg kodów w kolejności indeksu), ładowane po kliknięciu w pole.
- Zrzut z makiety nie obejmował telefonu (podgląd martwy w kroku „Telefon”); wybór „mała sala po liczbach” oparty na opisie.

- **Harmonogram obrad** (grudzień 2026, wybory `ux/wybory/sejmomat-harmonogram-ux.json`, makieta `ux/makiety/harmonogram/`):
  `harmonogram-obrad.html` to jedna lista dzień po dniu (`sejmomat/plan.py`, `templates/timetable.html`,
  `static/plan.js`, testy `tests/test_plan.py`, `tests/plan.test.js`). Wiersze godzin łączy z punktami porządku po
  **numerach druków**, nigdy po numerze punktu (numery planu to numery końcowego porządku, a API wcześniej podaje
  planowany: stara strona przypisywała godziny cudzym punktom). Bez planu godzin strona pokazuje listy porządku bez godzin
  i zdanie Marszałka o kolejności z API. Wiersz to jedna linia (rodzaj, krótka nazwa, kto wniósł projekt, nigdy klub),
  rozwija się do pełnego tytułu, zdania AI i akcji. Przeglądarka dokłada głosowania z API Sejmu w dni posiedzenia
  (liczba, godziny, pasek wyniku ostatniego głosowania punktu; blok głosowań: początek i opóźnienie od 10 minut),
  „teraz wg planu”, tematy czytelnika, filtry, zwijanie minionych dni, zakładki dni na telefonie. Kalendarz
  `kalendarz/harmonogram.ics` (godziny punktów, przed planem same dni) i kanał `kanal/harmonogram.xml` (nowy wpis przy
  każdej zmianie planu, guid z odciskiem planu). Stary `progress.js` i `_plan_progress` usunięte.
  Własny odtwarzacz (0.4.14): wideo bez kontrolek przeglądarki, pasek w kolorach klubów jest jedynym paskiem czasu
  (przeciąganie; dymek z chwilą, mówcą, klubem i rolą), czas, dźwięk, napisy (CC), pełny ekran całego `.spx-player`
  (pasek i przyciski chowają się po 3 s odtwarzania; na iPhonie zamiast pełnego ekranu odtwarzacz przykrywa okno).
  Klawisze: spacja/K, ← → 5 s, F, M, C.

## Writing copy for the site

From the content audit of 28 October 2026 (Clear Writing): keep what a reader sees at once short.

- A section opens with one sentence on what its table or chart shows, with a figure if there is one, and any
  rule that changes how its figures read (e.g. "za" meaning rejection of a Senate amendment).
- A definition goes in a column header or that first sentence before it goes anywhere else.
- Where data comes from, and method a reader does not need to read the figure, go in Metodologia
  (`templates/method.html`: a section per data source and per feature, shared ones in the catalog, ids the same in
  both languages). Pages carry no "Skąd są dane?" panels or source notes; the footer names the sources and links it
  (cleared out in December 2026).
- The shared expander, `{% call how(_("Jak liczymy?")) %}<p>…</p>{% endcall %}` (`templates/_macros.html`), only
  for a rule that changes the result and does not fit in a sentence: at most two sentences, ending with
  `<a href="{{ root }}metodologia.html#…">{{ _("Więcej w metodologii") }}</a>`. One per section at most.
- Legends, warnings about the text beside them, instructions on interactive pages and AI labels stay on the page.
- No "Kliknij…" / "Najedź…" instructions; no em dashes in new copy (colon, comma or full stop);
  numbers in sentences through `plural`; "niezrzeszony" rather than "niez." where there is room.
- Card and ranking titles state the fact ("Najwięcej…", "Najmniej…"), the same way for every club.
- English lives in the gettext catalog `locale/en/LC_MESSAGES/messages.po` (msgid: the Polish text). After
  adding or changing Polish strings run `tools/i18n.sh`: new strings come in empty, changed ones "fuzzy" with
  the old English; write the English and drop the flag (`locale/README.md`). A label defined in a table or
  constant and translated later is marked `N_("…")` where it is defined; never build a msgid by joining
  strings. Browser scripts translate with `gettext("…")` (window.gettext, from `templates/base.html`; the texts in `dane/slowa-en.js`, written by the build, never in the pages). `tests/test_i18n.py` fails while anything lacks English.

## State (14 October 2026)

Live on sejmomat.pl:

- **Day summaries** (`sejmomat/social.py`, `sejmomat/card.py`,
  `podsumowania.html`, `api/v1/summaries.json`): per voting day a
  summary image with a "Zobacz więcej na sejmomat.pl" footer, a caption,
  and text posts; copy, download and share buttons. Figures come straight
  from the data, no language model. Images use Noto Sans (installed in
  `update.yml`).
- **Votes by sitting** on MP and club pages (`templates/_breakdown.html`,
  `static/breakdown.js`): per-sitting rows, each opening every vote, with
  missed votes and breaks of the club line flagged; sitting pages link to
  each club's breakdown (`klub/X.html#posiedzenie-N`).
- **Speeches in the chamber** (see README, "Speeches in the chamber").
  `sejmomat/speeches.py` fetches transcripts into
  `data/speeches/<date>.json` (5 December 2025 was in sittings 46 and 47: 46's is `<date>-46.json`, so never take a
  date for one transcript; the whole term from 13 November 2023 is
  committed; `fetch` adds new days, a few hundred requests per sitting
  day). MP, club and bill pages have a "Wystąpienia" section: word clouds
  on MP and club pages (Morfeusz 2 / SGJP dictionary forms, dependency
  `morfeusz2`; a click on a word in an MP's cloud searches their speeches
  in all its forms); MP and bill pages list speeches with text, video,
  transcript link and the bill's vote; voting pages link to the bill's
  debate. Full build: about 80–150 s and 2.2 GB of memory; speech files
  `dane/wystapienia/` 130 MB and `dane/debaty/` 94 MB.
- **Sejmdle independents:** the coalition/opposition conditions
  (Prezydium, Siatka) count each independent MP with the side they vote
  with: coalition if at least 60% of their ballots in the contested final
  votes matched the coalition majority's choice, opposition at 40% or
  less, otherwise neither.

- **Look:** the header logo is `static/logo.svg` (Monoton, drawn by
  `brand/make.py`, which also makes the social media images in
  `brand/out/`), shown as a CSS mask in the accent colour. Light/dark
  switch in the header (`data-theme` on `<html>`, localStorage
  `sejmomat-theme`, also read by Sejmdle). MP and club pages show their
  sections as tabs (`templates/_tabs.html`, script in `static/app.js`);
  ids inside a section still work as links. Club pages tag former members.
  Styles in the "Wygląd" menu: Sejmomat, Klasyczny (`static/klasyczny.css`) and Neon (branch
  `cyberpunk-theme`: `static/neon.css`, motion in `static/neon.js`: a boot screen once a visit, typed
  headings, figures that decrypt, glitches, "kworum" typed anywhere; none of it under reduced motion).
  Neon is a cyberdeck terminal: monospace interface, panels with corner brackets, a status bar, the page
  printed piece by piece (hidden from the first paint by `html.nx-pre`, shown by CSS after 2.5 s if the
  script never runs), photos glitching while they load and switched on like a CRT. The share window's
  drawn images (MP, two MPs, two clubs; `static/card.js` `look`) can be Neon too ("Styl" in the window,
  at first the reader's style); the day and club images are the build's PNGs and stay as they are.
  A club's sitting breakdown folds its MPs away ("Posłowie klubu na tym posiedzeniu (N)", closed at first).
  A further style is a meta `sejmomat-style-<name>` in `templates/base.html` (stylesheet, optional
  `data-js`) plus a button in `_header.html`; `static/header.js` and the head script handle the rest.
  Word clouds leave out the words of a club's name.
- **Images to share** on club and MP pages ("Grafika do udostępnienia"):
  a term overview and the latest sitting, in Polish. Club images are made
  with the site (`sejmomat/card.py`, `dane/karty/klub/`); an MP's is drawn
  in the reader's browser on a click (`static/card.js`, same layout as
  `card.py`; the photo comes from the Sejm's API, which allows it) and
  handed over as a download, with nothing kept. MP term images carry "TOP N%"
  badges (1, 5, 10 or 20) on turnout, speeches and questions, against the
  sitting MPs, ties counted against the MP (`build.mp_standing`); captions
  of the A-to-Z posts repeat them. The day summaries page
  (`podsumowania.html`) is for readers; the ready-made posts are only in
  `api/v1/summaries.json`.

- **Upcoming sitting** (`nadchodzace-posiedzenie.html`, also a card on the
  home page and the sittings list): the agenda of the next sitting or the
  one under way, from the Sejm's calendar (`sejmomat/agenda.py`,
  `data/proceedings.json`, refreshed by `fetch`), with items linked to
  prints, bills and the MPs who present them. Scheduled updates now also
  run in the 7 days before a sitting, when the agenda comes out and changes
  (`sejmomat/sitting_days.py`, LEAD_DAYS). On sitting days updates also run
  hourly, 8:00–1:59 Warsaw time (cron "17 * * * *", `sitting_days hourly`). GitHub does not keep to it:
  on 2-3 December 2026 the scheduled runs came hours apart (none between 05:25 and 17:00 UTC on a sitting day).
- **Live stream** (`static/live.js`, `_cards.live_box`, on the home page and
  the upcoming sitting page): on the sitting's days the browser asks
  `videos/today` for the plenary stream ("posiedzenie") and plays it muted
  with hls.js (lowest quality first, capped to the player's size). The
  Sejm's own player (`playerLinkIFrame`) cannot be framed: its bot
  protection loops. The API has no live "point under discussion";
  transcripts come out hours later.
- **Agenda on sitting pages** ("Porządek obrad" tab): `data/proceedings.json`
  keeps every sitting's agenda (`agenda.by_sitting()`; later lists continue
  from `<ol start>`). Item numbers are the speeches' "point" and the votes'
  "Pkt. N", which link each item to its speakers (transcript links), votes,
  and a recording per day (`speeches.item_clips`, played by `static/clips.js`).
  Right after a sitting the API's agenda is still the planned one (several lists,
  each numbered from 1; items renumbered and added at the sitting); then
  `agenda.renumber` numbers the items from the votes' "Pkt. N" and the speeches'
  points (by prints, else wording), adds items named only in votes, and lists the
  planned items never taken up last. Once the Sejm publishes the final agenda it
  fits and nothing changes.

- **Committees** (`komisje.html`, `komisja/<code>.html`, "Komisje" in the
  nav): members, meetings with agenda, joint committees, recording and
  transcript links; bills discussed (from print numbers on the agenda) also
  on bill pages ("W komisjach"); MP pages have a "Komisje" tab.
  `sejmomat/committees.py` keeps `data/committee_sittings.json`: one request
  per committee for the meetings, plus a HEAD request per meeting to see
  whether its transcript PDF is out. The API answers those slowly (the
  first full check took 5.5 hours, run locally); afterwards only meetings
  of the last 60 days still without a transcript are checked again.
  Transcripts are linked, not read: they have no times per speaker.

- **Committee membership changes** (branch `sklady`, 20 November 2026): `komisje-zmiany.html` (section Komisje,
  now with a submenu), a "Zmiany w składzie" tab and a "W komisji od" column on committee pages, and the changes
  on the vote that adopted them. The API has no membership history, so `sejmomat/memberships.py` reads the
  Presidium's motions already in `data/prints/` (change lists, by-elections, whole memberships; headings over two
  lines, prose motions, accusative names matched to MPs without diacritics, renamed committees in `RENAMED`), dates
  each by its vote and replays them. Checked against the API's members now: 1,053 of 1,055 seats agree; 95 seats
  the replay keeps are memberships that ended without a motion (MPs who became ministers or deputy ministers, or
  left the Sejm), shown as former members "bez uchwały". `fetch` now also fetches every such motion from the
  list of all prints (two, 119 and 120, were never cited by a vote's title).
  The changes page filters by club (`?klub=`, static/app.js): only that club's MPs stay in each motion.
- **First-day club ids merged:** on 13 November 2023 three clubs voted
  under provisional ids (PSL, Nowa_Lewica, Polska2050) and switched the next
  day; `model.merge_opening_ids()` counts those votes under the lasting id
  (PSL-TD, Lewica, Polska2050-TD) when the data is loaded. The later, real
  Polska2050 club is unaffected.
- **RCL link** on government bill pages (`data/rcl.json`, from the Sejm
  API's process records; `fetch.fetch_rcl()`). RCL's own site disallows
  crawling (robots.txt `Disallow: /`), so we only link to it; a request to
  RCL for data is up to the owner. Favicon: `static/favicon.*`, made by
  `brand/make.py`.

- **Interpellations and written questions** (`interpelacje.html`, nav
  "Interpelacje"; "Interpelacje" tabs on MP and club pages; a column on the
  MP list): `sejmomat/questions.py` keeps `data/questions.json` (no texts;
  titles link to the Sejm), refreshed in full by `fetch` (about 50 requests,
  a minute). Figures: answered share, median days to the first real answer
  (deadline extensions do not count), answers after the deadline
  (answerDelayedDays), unanswered past the 21 days. MP pages show the
  latest 100; the rest load from `dane/pytania/<id>.json`
  (`static/questions.js`). "Metodologia" moved from the nav to the footer
  to keep the header on one line.

- **Posts to share by hand** (`python -m sejmomat.posts [date] [--days N]`,
  `sejmomat/posts.py`): writes `posts/<date>/` (not in git) with images
  and `posts.txt` (caption and alt text each). "MPs from A to Z": the MPs
  serving on 18 October 2026 by surname, fixed in `data/posts_order.json`; a club and a
  minister once a week each; the voting-day summary the morning after.
  **A to Z on X** (6 December 2026, `.github/workflows/social-adoz.yml`, `python -m sejmomat.posts post`,
  tests `tests/test_posts_adoz.py`): 1 and 2 MPs on alternate days from `SERIES_START` (8 December 2026)
  to `SERIES_END` (15 October 2027: the election must be a Sunday 13 October-11 November 2027, the
  earliest 17 October, silence from the 16th; move it once the President sets the date). Runs at 10:00
  and 17:00 UTC: before 15:00 Warsaw one MP, after it the rest of the day's share; a day's share keeps an
  even line to the end (`due_today`), so missed runs are made up, at most 3 a day. Posted MPs in
  `data/social.json` ("adoz": id -> day, per service "mp:<id>"); MPs who left are skipped, their number
  kept. Same `concurrency: social` as social.yml (the X token). A manual run without "publish" shows the
  posts and touches no token. The hand-made folders follow the same schedule.
  Cards: `card.mp_term` (the browser's `static/card.js` draws the same),
  `card.minister`, `card.club_term`. Needs a `git pull` first, about 2
  minutes (it loads the whole build context).

- **Terms served** on MP pages, the MP list ("Kadencje") and the MP cards:
  matched by name and birth date in `data/past_terms.json` (MP lists of the
  earlier terms, fetched once by `fetch.fetch_past_terms()`). The API has
  them only from the III term (1997), so counts are "od 1997" where the
  record reaches back that far. Social media images carry the white
  wordmark (`static/logo-white.png`, made by `brand/make.py`) in the footer;
  MP posts use #SejmOdADoZ (also on their images) and emoji bullets; terms
  are spelt out ("szósta kadencja"). Post captions carry no links, not even
  the bare domain (the owner's rule: links cut reach); the images name
  sejmomat.pl in their footer.

- **Sejmdle is daily:** the endless test mode is gone; one set of puzzles
  a day, numbered from 1 October 2026 (#1), and an archive picker
  (`?dzien=YYYY-MM-DD`) to play any earlier day; shared results link to
  their day. Past puzzles are drawn from today's data, so a day's puzzle
  can shift slightly as data grows.
- **"Uzupełnij słowo"** (Sejmdle tab, daily, in the archive): three passages
  of real speeches a day with 2, 3 and 4 blanks (`sejmomat/fillgaps.py`,
  `api/v1/slowa/<day>.json`, written 60 days ahead since the site is not
  rebuilt daily). Speakers' clubs in turn; passages naming parties, clubs
  or MPs are left out; blanks are frequent nouns/adjectives whose word does
  not come up again in the passage. Other forms of the word (Morfeusz
  generate) earn 2 points instead of 3. A day uses speeches from at least
  two days before it.
- **"Twarze w minutę"** (Sejmdle tab): as many MP photos named as possible
  in 60 seconds (+1 right, −1 wrong, skipping free), with daily and all-time
  leaderboards (nickname only). The one server-side piece:
  `server/speedrun.php`, copied by the build to `/srv/speedrun.php` (PHP on
  Hostinger). It deals the run inside an encrypted token, serves the photos
  (so their addresses do not give the answers away), checks and timestamps
  every answer (revealed only once given; none after the minute) and
  finishes each run once; nicknames are filtered. Data (JSON files with
  locking, secret key, cached photos) goes to `domains/sejmomat.pl/speedrun-data`
  outside the web folder, or `srv/data/` (closed to the web, excluded from
  the upload's delete) if the host does not allow that. Address hashes for
  rate limiting are deleted after three days. Test locally with
  `podman run -p 127.0.0.1:8800:8800 -v "$PWD/site":/app:Z -w /app php:8.3-cli php -S 0.0.0.0:8800`.
- **Upload retries:** the deploy step tries rsync three times, a minute
  apart (the host's SSH times out now and then).

- **Own stream with captions** (`tools/livestream.py`, run locally, not part of
  the site): the Sejm's plenary stream through ffmpeg, ~150 s behind live (ffmpeg told to start at the playlist's first segment, `-live_start_index 0`; without it a live playlist plays from near its end) (or a
  replay from `--at "YYYY-MM-DD HH:MM"`), with a caption box in the bottom left (the cards' style) for the agenda item,
  its tags and the latest vote with its result, each shown when the picture
  reaches it (the clock is ffmpeg's position, not the wall clock). Out to a
  preview window, a file, or RTMP (`SEJMOMAT_RTMP`, `--out rtmp`). The live DVR
  playlists respect `start`; with `stop` the archive answers and ignores it.
  Between votes: the speaker read from the broadcast's caption (with a
  Koalicja/Opozycja tag) and fact cards from `api/v1/ciekawostki.json`
  (`sejmomat/facts.py`), one every 60 s, related cards kept apart; during a
  longer speech the speaker's club's Top 5s; one card in 8 points to Sejmdle
  or buycoffee (not with `--demo`).
  On a server: `tools/vps/setup.sh` (Debian/Ubuntu, clones to `/opt/sejmomat`)
  installs the `sejmomat-live` systemd service (`--wait`: waits for the day's
  sitting; key in `/etc/sejmomat-live.env`) and `sejmomat-pull.timer` (git pull
  every 10 min, for the amendment prints CI commits on sitting days);
  `tools/vps/test-stream.sh` sends a replay to the same address as a test.
  Holding screen (17 November 2026): with `--wait --out rtmp` the stream goes on air `SEJMOMAT_HOLDING`
  (10) minutes before the sitting's planned start with a "Start o 10:00" card (`Overlay.holding`, the
  minutes left, break music), its own ffmpeg until the picture (`--delay` behind) reaches the start; 0 turns it off.
  Found on YouTube (17 November 2026: the stream did not come up in search; category was Entertainment, no
  description, embedding off): the title leads with "Sejm na żywo"; `live_chat.publicize` gives each day's broadcast
  a description from the day's timetable (items with print links, the site's live pages, hashtags), tags, category
  News & Politics, Polish, embedding on, and a thumbnail (`Overlay.thumbnail`; the channel is verified). `--wait`
  makes the broadcast 12 h ahead (`SCHEDULE_AHEAD`, as soon as `videos/today` lists the sitting), so it is listed
  as upcoming; done again when the stream goes on air, as the timetable changes. About 100 quota units each time.
  The video CDN (blueonline) answers only Polish addresses (its picker also hands
  out edges inside Vectra's network; `FALLBACK_EDGES` lists one that answers
  elsewhere in Poland), so the stream server needs a Polish IP address. A server
  abroad would have to fetch the video through a proxy in Poland,
  `SEJMOMAT_VIDEO_PROXY` (tinyproxy, `tools/vps/proxy-setup.sh`, limited to the
  stream server and *.blueonline.tv).
  Captions name the item from the vote's own title: the API's agenda is the planned
  one (several lists, each from 1) and items are renumbered at the sitting.
- **Planned timetable and overruns** (5 November 2026): the API's `proceedings/N` → `schedule`
  ("Przybliżony czas rozpatrywania punktów porządku dziennego": time slots with "pkt N", voting
  blocks), kept by `agenda.fetch()` in `data/proceedings.json` (the API empties it once the sitting
  is over), parsed by `agenda.timetable()`. The stream reloads it every 10 min and `tools/live_plan.py`
  says where the sitting is: the delay from each run of votes against its planned block (matched by
  "Pkt. N", else by time; up to 10 min late counts as on time), or a planned block not begun by now;
  each sitting day on its own (before 6:00 counts with the day before). The bar: "Punkt 5 wg planu"
  with no speaker named, "Wg harmonogramu: …" under a speaker, "opóźnienie ok. 40 min" from 15 min;
  breaks: "Harmonogram obrad" (turns with the agenda), the slot now lit, those ahead with the delay;
  the log notes each change. Tests: `tests/test_live_plan.py`. Not measured yet against transcripts
  (no timetable was kept before sitting 68). Items are named by their law's subject (`live_plan.subject`:
  "Punkt 5 · o systemie oświaty · druk nr 3278"). The bill debated by the plan also reaches viewers as a
  card every ~5 min ("Przeczytaj ustawę, o której debatują: sejmomat.pl/3278", BILL_CARD_EVERY), a chat
  message every 15 min (PLAN_LINK_EVERY) and a reply to "!punkt" (the chat read once a minute, 5 units a
  read, one reply a minute; `VoteChat.command`). The plan moved by hand from the chat: "!nowypunkt" (the
  next item has begun now) and "!poprzednipunkt" (still on the previous one), from the channel, its
  moderators or `SEJMOMAT_CHAT_ADMINS` (default AdamKoscielakRZM; a display name is not unique, so a
  moderator is safer); it holds until votes after it are measured (`live_plan.step`, `delay(manual=…)`).
  "!mowca Imię Nazwisko" (same people) names the speaker: the one MP every word matches, as if the
  caption had named them; anything else ("!mowca minister finansów") is shown as written. The speaker
  and the chair are kept in `~/.cache/sejmomat-live.json` ("!marszalek [wicemarszałek] Imię Nazwisko", same people,
  sets the chair: the Presidium first, `live_speaker.PRESIDIUM`) and named again after a restart within 10 min.
  Viewers: "!opoznienie" (how late against the plan, linking harmonogram-obrad.html); "!punkt 12" from the
  channel or its moderators moves the plan so item 12 starts now. **harmonogram-obrad.html** (menu
  Posiedzenia, `templates/timetable.html`): the kept timetable of the sitting under way or next by day
  (`agenda.timetable_days`, item names by `agenda.subject`, shared with the stream), the slot planned for
  now marked in the browser.
- **Vote links in the stream's chat** (`tools/live_chat.py`, started by `livestream.py` when it
  streams to RTMP live, or a replay with `--announce`, and the YouTube login is in
  `/etc/sejmomat-live.env`; `--no-chat` turns it off): a message per vote as the picture reaches it
  (`POST_AFTER` 6 s), worded by `votes.motion`/`votes.outcome` (a passed Senate-amendment vote is the
  amendment rejected), linking `glosowanie-na-zywo.html`. Amendments go into their bill's final-vote
  line; a run with no final vote (the Senate's) and a run of "skrócenie terminu" motions get one
  message each. 22 October 2026: 260 votes, 56 messages, about 1,100 of the 10,000 daily quota units
  (20 a message). `preview <sitting>` shows the messages, nothing sent; `test "text"` sends one.
  Login: a Google Cloud project with the YouTube Data API v3, an OAuth client "Desktop app", its
  consent screen "In production" (in "Testing" the refresh token lapses after 7 days); `auth` signs in
  as @Sejmomat and prints the three `SEJMOMAT_YT_*` lines. Tests: `tests/test_live_chat.py`.
  Messages wait `SEJMOMAT_CHAT_LAG` (12 s) more, as viewers see the video after the chat. With the
  login, a live sitting's broadcast is also titled "N. Posiedzenie Sejmu, dzień 2 | Lepsza Transmisja" (the day only for sittings of several days) once on
  air (`keep_title`, `SEJMOMAT_YT_TITLE`). `broadcast "title"` makes an unlisted test broadcast with its
  own key (`TEST_RTMP=… test-stream.sh "…" 8 chat`); `title "…"` renames the one live now.
  Each sitting day gets its own broadcast (6 November 2026: with auto-stop off, YouTube started none for
  the second day and the video went nowhere): before going on air the stream ends a broadcast left on air
  from a previous day (`live_chat.close_before`), then keeps one live on its key since the day's video
  began or a scheduled one waiting on it, else makes one (`live_chat.prepare`: public, `SEJMOMAT_YT_PRIVACY`,
  auto-start on, auto-stop off, bound to SEJMOMAT_RTMP's key); when the Sejm's video for the day has ended
  (its endDateTime past) it ends the broadcast (`close_now`). By hand: `prepare 68`, `end`.
  On the 4-vCPU VPS the stream fell ~10 s a minute behind with x264 veryfast: now superfast
  (`SEJMOMAT_PRESET`, ultrafast if still behind), overlay blended in yuv420, Tesseract on one thread at
  nice 10. A steady "behind real time" is fine; a growing one is not.
- **Clips of past sittings** (`tools/clips.py`, run on a Polish address, writes
  `clips/`, not in git): `list` (closest decisive votes, one per bill), `bill
  S:N` (the debate that led to the vote, the latest day up to it with 8+ speeches
  on the bill's prints, then its votes), `votes DAY`; a title and description
  per video. Uses `livestream.py --fast --transcript` (speakers from
  data/speeches, no OCR; file output at constant quality, finished properly).
  **After a sitting** (branch `skroty-posiedzen`, 8 December 2026): `sitting N` ranks the sitting's
  controversial bills (coalition and opposition "for" shares 50 points apart, or a margin of 30 or less;
  `--all` for every bill) by closeness, split, debate length and AI summary; `--make` renders the top 3
  (`--pick 1,3`): per bill one video, the debate's main unbroken stretch then its votes, with YouTube chapters
  for the rapporteur, each club's statement and the questions; for the top bill (`--clubs N`) each club's
  statement also on its own (cut from the finished video); and one "Najważniejsze głosowania" compilation (the
  chosen bills' final votes and those decided by 20 or fewer). The club round is found from the debate's shape
  (`club_round`: after the rapporteur and any minister, one speech per club of 75 s or more; two MPs of a club in a
  row share its time; a club again or a shorter speech ends it), clubs as the MPs voted that sitting; checked on
  sittings 70 and 71 (budget: all 10 clubs and koła in order). Each video gets `<name>.meta.json` (order, title,
  description, playlist). `upload clips/posiedzenie-N [--dry-run] [--privacy private|unlisted|public]`
  (`tools/yt_upload.py`, the chat's SEJMOMAT_YT_* login; resumable upload, a playlist per sitting kept in
  `playlist.json`) sends them in order and writes each video_id back; on quotaExceeded or uploadLimitExceeded it
  stops and the next run goes on. 14 December 2026: the channel's own daily upload limit came first (10 uploads,
  uploadLimitExceeded), not the API quota, so the chat's quota on sitting days is not touched. Run from the VPS
  (it has the login): `/root/skroty` holds a copy of the checkout with this branch's tools (`repo/`, renders on
  its Polish address; MP photos from `~/.cache/sejmomat-live/photos`, the Sejm's photo API answers in ~9 s there)
  and the clips folders copied from the PC. Until the API project passes YouTube's
  audit (the "Audit and Quota Extension Form"), API uploads stay private whatever is asked.

- **Header** (`templates/_header.html`, `static/header.css`, `static/header.js`): one row
  at every width; Posiedzenia and Posłowie with submenus (hover, or their ▾ button), search
  folded into a button, Sejmdle as a pill beside it; sticky from 1060px; on phones the
  language switch is in the menu. The same partial is put into Sejmdle's page by the build
  (marker `<!-- sejmomat-header -->` in `games/sejmdle/index.html`). Pages of a section carry
  a row of links to the others (`templates/_section_nav.html`). Paragraphs are capped at 75
  characters only inside `.prose` (method, privacy, API).
- **Personalised home page** (`static/home.js`, `dane/zainteresowania.json` from
  `sejmomat/interests.py`, interests in `data/interests.json`, 11 of them): was / now / next,
  the topic survey (kept in the browser), cards, the feed by sitting, one suggested MP per club.
- **Broadcast schedule** (`transmisje.html`, `static/schedule.js`): the Sejm's API in the
  browser, three weeks ahead, filters, live and recorded broadcasts played on the page.
- **Sejmomat's own YouTube stream** (`server/youtube-live.php`, copied to `/srv/`, checks
  youtube.com/@Sejmomat/live at most once a minute; `static/yt.js`): when it is live it takes
  the Sejm stream's place on the home page, the upcoming sitting page and the schedule. It
  starts by itself only with consent ("Zgadzam się", consent version 3/5), else a Play box.
- **Speaker cards in the stream** start when the speaker begins: the name caption is read by a
  second ffmpeg `LOOKAHEAD` (25 s) ahead of the picture and backdated by `CAPTION_LAG` (8 s,
  measured with `tools/caption_lag.py`: median 12 s over 73 speeches). Reading the caption
  inside the picture's ffmpeg did not find speakers; `--no-lookahead` reads level with it.
- **Agenda board in the stream** (on `main` and the VPS since 3 December 2026; `tools/live_board.py`, tests
  `tests/test_live_board.py`): Camera 4 of the broadcast (ENC32 in `otherVideoLinks`, every sitting since
  at least June 2026; `SEJMOMAT_BOARD_ENC`, `off` for none) shows the hall's board, black on white: the item
  ("Pkt 13. porz. dzien."), who has the floor (bold), the next up to five, "(pozostało N)" (counting the
  speaker), the speaking clock (red, negative, over time); also one speaker with their role ("sprawozdawca
  Komisji poseł"), question time (asker, answering minister), an item's card with its prints, the sitting's
  title card in breaks. A third ffmpeg reads its 384p picture (read as well as 720p), keyframes only, a frame
  every 5 s, as far ahead as the captions; Tesseract only when the text part changed (the clock excluded).
  Bold is told by ink share (bold ~0.39, regular ~0.24; `BOLD` 0.31). Names matched to MPs (surname, first
  name, club); names not matched are not shown. Checked on 103 frames of 3 December (every 5 min): every
  item, speaker and queue right. Uses: (1) `where()` takes the board's item over the plan's guess (a new item
  once read twice and on the timetable), so the bar, bill and AI cards and `!punkt` follow it; "wg planu"
  dropped, the bar's info turn says "Punkt wg tablicy w sali obrad"; (2) the lineup on the bar: "Następny
  mówca" (or "Następne pytanie" in a round of questions) with the next name, unfolding upwards into "Kolejni
  mówcy" (four, then "i jeszcze N osób") for 12 s when the next one changes and every 90 s; (3) the log notes
  each item and speaker change ("tablica: punkt 19", "tablica: przemawia …; następny: …"), the timed truth
  `tools/plan_bench.py` lacked, roles included.
- **The stream's cards** (redesign, 3-4 December 2026; `Overlay.speaker_base`, `point_base`, `timer`, `card_head`): while
  someone has the floor, a speaker card (820 px, `CARD_W`, ends before the pop-ups bottom right): club-colour edge, photo
  (initials for a minister from outside the Sejm), NA MÓWNICY with PROWADZI and the chair on the right, the name with the
  club's pills (`name_fit`: middle names dropped, then smaller, then cut), facts as labels over values (OKRĘG, NA
  MÓWNICY OD, WYSTĄPIEŃ W KADENCJI), a band with PUNKT N in spaced capitals, the title (scrolls) and an outlined DRUK
  tag, and a timer column from the board's clock (`live_board.read_clock`, digits only, every `CLOCK_EVERY` 10 s,
  counted down on the picture's clock between; ZOSTAŁO, a bar, "z 1:30" = the clock as the speaker began; PONAD CZAS in
  red), only when the board's speaker is the bar's. A new speaker is introduced for `SPEAKER_SECONDS` on the card widened
  across the picture (`CARD_WIDE`, `INTRO_ANIM` 0.5 s each way) with FREKWENCJA, WYŁAMANIA, INTERPELACJE (ZMIANY KLUBU
  unless 0) beside the name, in place of the speaker pop-up. Then, for a club changer, "Ścieżka klubowa" for
  `PATH_SECONDS` (12 s, `Overlay.club_path`): a timeline of their clubs this term with dates and votes cast, the present
  one lit, from the site's `api/v1/mps/<id>.json` clubHistory (fetched in the background the first time they are on
  the card; 76 MPs on 3 December 2026, Jakubiak 5 changes). Checked on a replay of Sachajko, 3 December 15:25. Nobody on the floor: the item's card (PUNKT N [WG PLANU],
  subject, DRUK / HARMONOGRAM / OSTATNIE GŁOSOWANIE). The lineup, the bar's other states and the pop-up cards (fact,
  Top 5, region, AI, promo: `card_head`, no slanted strip) share the type (spaced capitals, SemiBold) and panel. The
  break and vote scenes (lists, the chamber, a vote's result, text and AI scenes, the small result window) lost the
  gradient strip and yellow rule for the accent edge and a solid lighter-navy line under the heading (`scene_edge`,
  `SCENE_RULE`; a see-through line came out speckled), titles in SemiBold as written; the break's tag is navy with
  spaced capitals beside a yellow clock. The comparisons keep their club-colour plates. Type: variable Noto Sans in `tools/fonts/`
  (`Overlay.vfont`; the VPS's Debian Noto has no SemiBold). The lineup's strip says when the board's list should end
  ("koniec pytań / wystąpień ok. HH:MM": speeches left times the median of the list's latest, questions and speeches
  apart). Checked on replays of 3 December 2026 (17:20) and `tools/cards_pdf.py` (now skips data pages it cannot draw).
- **Breaks in the stream:** the caption reader also saves a 64x36 thumbnail; held on the
  wide shot of the hall (`tools/break/*.png`, mean difference ≤ 18) for 60 s, with no vote
  for 2 min and no speaker named for 3 min, it is a break (from the stream's first picture,
  at once: before the sitting opens). Then, over the hall, in turn every 20 s: the agenda
  (items voted on today marked by their prints), two comparisons (`facts.comparisons`:
  coalition vs opposition clubs by size, closest allies and furthest apart, and per
  constituency its most active coalition and opposition speakers), today's votes, two more.
  It ends when the shot changes or a speaker is named. Tested on 22 October 2026
  (16:29:45–17:05:27). `python tools/cards_pdf.py` prints every card and comparison.
- **Posłowie z regionu** (`facts.regions`): a card per constituency with its MPs and their
  speeches, five a page; shown once per speech while one of them speaks, before their club's
  cards. Captions are snapshotted every second (some are readable for little more than one).

- **Home page as a dashboard** (28 October 2026): was/now/next, "Ważne dla Ciebie" (link to
  `wydarzenia.html`, every event in the reader's topics), suggested MPs (short cards of one size;
  "Zobacz więcej" opens `posel/N.html?tematy=…` with a "W Twoich tematach" panel,
  `static/mp-topics.js`), and a "Grafiki do udostępnienia" window (`static/share.js`: a voting
  day, club or MP, or two MPs / two clubs side by side, drawn by `static/card.js`, now a module).
  The latest sitting moved to `ostatnie-posiedzenie.html`. The home page's player opens only on
  "Oglądaj transmisję" (`live_box(on_request=true)`). Header: full width, search always a field,
  sections behind Menu below 1280px. Breaks of the club line are neutral everywhere (no red, no
  side lit as a winner in comparisons; overlay rows `"better": "none"`).

- **Readers' data in MySQL** (stage 1 of `docs/dane.md`, 17 December 2026; `server/store.php`, shared by `fantasy.php`,
  `ai-request.php` and `speedrun.php`): league accounts, sessions, emails, reminders, Kompas answers, the AI request queue
  and the speedrun boards are kept in the hosting's MySQL (MariaDB) when `fantasy-data/config.php` has `db_name`,
  `db_user`, `db_pass` (`db_host` localhost; `db_dsn` overrides, the tests use SQLite), else in the JSON files as before.
  What was a file is a collection (`sm_records`: one row per entry, first-added order kept); `store_update` holds a
  `GET_LOCK` on the collection and writes only changed entries in one transaction. The first use of a collection imports
  its file, reads it back, records it in `sm_moved` and deletes the file. Runs in progress, pending claims, rate counters,
  keys and cached photos stay files. Checked against MariaDB: 4 processes x 50 updates of one counter end at 200.
- **Sejmowa liga** (fantasy game, `liga.html`; branch `fantasy` until launch): ten MPs in six positions
  (Mówca, Buntownik, Lojalista, Klikacz, Zwycięzca, Opozycjonista), budget 80.5, at most 2 a club, a
  captain; each sitting a kolejka (keyed by its first day), locked at 00:00 Warsaw on that day; FPL-style
  transfers (1 free, saved up to 2, −4 each extra; sell at the current price if it fell, half of a rise).
  `sejmomat/fantasy.py` (rules in one table) writes `api/v1/fantasy/game.json` (state open/live/off,
  prices by rank in form, ±0.5 a sitting) and `points/<day>.json` (final 2 days after the sitting);
  `tools/fantasy/simulate.py` replays the term with the same rules. `server/fantasy.php`: Google sign-in
  with the `openid` scope only (a keyed hash of the ID, a nickname), squads frozen at each lock, the
  leaderboard, optional email (double opt-in) for a reminder and a newsletter over the hosting's SMTP;
  data in `domains/sejmomat.pl/fantasy-data/` (or `srv/data/fantasy/`). Test locally with
  `dev_login` in the config (localhost only). Page: `templates/league.html`, `static/league.js`.
- **Seating plan on the home page** (`dane/sala.json`, `static/home.js` drawHall): every seat as in the
  Chancellery's plan (`data/seating.json`, read by `python tools/seating.py <plan.pdf>`, which prints
  anything it could not place; redo it when the Sejm publishes a new plan), MPs with a score of 4 or more
  in the reader's topics marked in three strengths (`interests.scored_mps`), the rest named on hover;
  foldable, the choice kept in localStorage (`sejmomat-sala`).
  Every plan of the real seats is drawn by `static/hall.js` (`SejmHall`: geometry, seats, the Mównica, the MP card
  with photo): the home page, `static/chamber.js` (Co gdyby?, Przewiduj) and the Kompas (page and share image); each
  page adds its own colours, hover and taps, and loads hall.js before its script (`data-term` for the photo fallback).
- **Support window** (`static/app.js` showSupport): once a day after 3 minutes on the site with consent
  (time counted in `sejmomat-support`), after 3 minutes on one page without it (nothing stored); the
  monthly support against the tiers (150, 200, 550 zł) from `static/wsparcie.json`, edited by hand
  (it counts only in the month of its `updated` date: from the 1st of the next month the window shows `baseline`, 20 zł)
  (a push publishes it in a minute).

- **Feedback round of 2 November 2026:** header sticky at every width; below 1600px (1500px until the Kompas item, 9 December 2026) the
  sections are a drawer from the right over the page (`.nav-backdrop`, `html.nav-locked`), each
  section's pages folded under its ▾; on phones the "Grafiki" pill replaces Sejmdle, which is in
  the menu. The seat card on the plan, opened by a tap, closes with its ×, a tap on the same seat,
  between seats or elsewhere, or Escape. **Towns:** `data/districts.json` (cities with powiat
  rights and powiat seats per constituency, from Polish Wikipedia by `tools/districts.py`, all
  314 powiats; each town's population from its article's infobox, `--population`) through `sejmomat/places.py`: the MP list's search and the plan's search find a
  constituency's MPs by any of its towns (from 4 letters) and name it ("Grudziądz: okręg nr 5
  (Toruń)"), the exact name first, then the biggest town (also in the Kompas's "Posłowie z Twojego okręgu"). **Sejmdle:** `sejmdle/` is a catalog of the games (pictures are inline SVG in
  `games/sejmdle/index.html`); each game has its own page `sejmdle/<page>.html`, written by the
  build from `games/sejmdle/game.html` (`sejmomat/sejmdle.py`, also run by the quick publish), with its
  archive. Old links (`sejmdle/#kim`, `?dzien=…#game`) redirect; shared results link the game's page.
  Looks like the rest of the site (December 2026): breadcrumbs, an h1, the games as a row of pills
  (`sejmdle.subnav`, like `_section_nav.html`), the day, archive and "Jak grać?" in one line under it; the site's
  surfaces, 1080px column, cards and buttons (`.btn.primary` = the site's `.btn`, a plain `.btn` its `.btn2`).
  `sejmdle.css` keeps its own copy of the tokens (it does not load `style.css`); the clue colours stay the games'.

- **Comparisons widened** (5 November 2026): a bill's print page ("…projekt ustawy…") shows what it
  would change in the acts in force ("Zmiany w obowiązującym prawie", `bill_changes`), so a bill before
  its first reading has it too; `fetch_acts` now also downloads acts that bill prints cite. Senate
  amendments are compared with the act as the Sejm passed it (`data/passed/<process>.txt`, the
  process's "textAfter3" PDF, `fetch.fetch_passed`, run by `fetch`; `print_text("u3:<root>")`), else with
  the latest committee report (`model.amendment_base`, a note on the page). An amendment matching
  nothing in its bill still shows its new wording as added (unless it has a word diff). `acts.resolve`
  reaches into a quote by any address its quoting text names, or by searching the quote (`_find_path`:
  "dodaje się art. 5a–5f" holds art. 5d), and reads "w pkt 5" as art. 1 pkt 5. Of 4,913 amendments
  3,565 are compared (was 1,708), 906 have none (was 1,950; mostly the budget's tables, resolutions,
  motions to reject, and amendments whose committee version of the bill could not be read).

- **Presidential vetoes** (branch `weta`, 15 November 2026): `weta.html` (section Ustawy) lists every law the
  President refused to sign, `weto/<print>.html` gives each one's reasons, and bill pages carry a note.
  `sejmomat/vetoes.py`: the processes' stages ("Wniosek Prezydenta (weto)", "Rozpatrywanie na forum Sejmu
  wniosku Prezydenta"), joint processes as one law, the override votes (3/5; votes.motion kind "veto": "za" =
  the veto overridden), Duda until 5 August 2025, Nawrocki after; also the referrals to the Constitutional
  Tribunal. The reasons are in the veto prints ("Wniosek Prezydenta RP o ponowne rozpatrzenie ustawy…"),
  which are scans: `vetoes.fetch()` (run by `fetch`) OCRs each new one once into `data/vetoes.json`. Most
  have no "Uzasadnienie" heading; the reasons start after "…motywuję następującymi względami".
- **AI summaries of bills** (`ai/index.html`, a fold-out on bill pages): `data/ai/bills.json`, written by
  Claude Sonnet 5.5 subagents from each bill's print (opening + justification, 40k characters), labelled
  as AI everywhere; they describe the bill as submitted, not its fate (the page shows that from data).
  First run: the 111 bills a model ranked most important (tier 1 of 4). For 6 of them (223, 316, 611, 703,
  1749, 3150) the stored print text is only a cover letter or annex, so they were summarised from the print's
  other attachments (the .docx with bill and justification, an OCR of the scan, the budget's act and
  justification). Tiers 2–3 not done yet; the ranking was a one-off and is not in the repo.
  15 November 2026: also the bills on sitting 69's agenda (32 more; Senate-resolution items have no print yet, so
  their bill was matched by the law's title against processes with a stage since mid-October). Shown open on the
  bill page (`templates/_ai.html`), folded on its votes, prints and veto; a bill with no votes yet (no bill page)
  on its print pages, from `ai_bills`. Keyed by the site's root (a joint bill: the lowest print, e.g. 2007 not 2010).
  3 December 2026: the bills on sittings 70 and 71 (30 more). Processes no longer list `prints`, so a Senate item's
  bill is the process number itself; 3278's title grew in the Sejm and was matched by hand. 3040's print is only the
  cover letter: summarised from its "ustawa i uzasadnienie" .docx (model Claude Opus 5.5).
  **In the stream** (`tools/live_ai.py`): the bill debated by the plan gets an AI card at most every 150 s
  (AI_CARD_EVERY; the summary, then its points a few to a card, in turn), and before a bill's first vote in a run
  and its vote on the whole, with no amendment to show, the summary full screen ("O czym jest projekt", badge
  STRESZCZENIE AI, AI_CYCLE 24 s). Found from any print of the bill (report → processPrint, joint prints);
  reloaded with the timetable every 10 min. Tests: `tests/test_live_ai.py`. Checked on replays of 22 October
  19:18 (vote 203, print 604) and 5 November 12:45 (debate on 3263).

- **Gdyby wszyscy byli** (`gdyby-wszyscy-byli.html`, menu Ustawy, 3 December 2026; `sejmomat/absences.py`, tests
  `tests/test_absences.py`): votes whose result the MPs who did not vote would have turned. The API records every
  non-vote as "ABSENT" (its `present` is always 0), so an MP counts as in the hall (usually took the card out) when
  they voted both within 10 min before and within 10 min after the vote, else away: 12.8% of the term's non-votes are
  in the hall. Each is added as their club voted (in its proportions); independents must not matter (the result
  turns whichever way they go); the vote's own rule (simple, absolute, statutory: reproduces all 5,321 results). Term:
  11 votes turned by the absent (e.g. 67-4, Kodeks karny, passed 217:213, ~224:227 with them), 4 by those in the hall
  (48-35, kryptoaktywa, 211:211 with 3 of Polska 2050 in the hall). MPs named only where their club voted against the
  result. Also per MP `absent`, `inHall`, `decidingAbsences`, `decidingInHall` in `api/v1/mps.json` (clubs: the
  deciding ones), rows in the MP and club comparisons (`static/card.js`, neutral), and vote pages split those who
  did not vote into "nieobecni" and "na sali, bez głosu" (`data-hall`, `static/app.js`).
  Same day, second round: `data/cannot_vote.json` (Król from 2026-10-23, Ziobro from 2025-10-18, Romanowski from
  2024-11-22: the day after their last vote) leaves out MPs who could not vote, from their absences and from every
  counterfactual. A third kind, "losers" (only the absent of the side that lost: 44 votes, e.g. 67-67, the
  coalition's Kodeks wyborczy failed 213:215 with Tusk, Domański, Szłapka away), and "na granicy" where a turn is
  under one whole vote (a divided club's fractions; an exact tie is not). Quorum checks never count. "Najbliższe
  głosowania" (`absences.close`): at most 3 MPs voting otherwise would have turned it, or the losing side's absent
  would have, or come within 2 (70-25: one short, Sterczewski in the hall had voted against before): 59 votes. A
  simulator on the page (`static/gdyby.js`, data embedded as `#sim-data`, ballots from `dane/glosy/<s>.json`):
  quick moves (all absent with their clubs, only the losing side's, those in the hall) and any MP's vote cycled;
  checked in jsdom on 70-25 (losers 223:222, Sterczewski against 223:223, fails).
- **Co gdyby?** (4 December 2026; the page above renamed, address kept): the simulator flips a whole club, or one of
  its factions (a picker in each club's row), to one choice or back. **Factions** (`sejmomat/factions.py`,
  `data/parties.json`, tests `tests/test_factions.py`): MPs grouped by party membership, present or past, checked by hand
  against Polish Wikipedia's party articles (a source per faction, `checked` date): Lewica ex-SLD / ex-Wiosna / Wspólne
  Jutro (ex-Razem), KO ex-Nowoczesna / ex-Inicjatywa Polska / Zieloni, PiS ex-Suwerenna Polska, Konfederacja Nowa Nadzieja /
  Ruch Narodowy; the rest of each club is its rest (Połuboczek out of NN in November 2026: rest, per the owner). A faction
  counts only while its MP votes with that club. "Frakcje w klubach" on the page: how often each faction's choice differed
  from the rest of its club (other factions included; at least 2 voting each side, no quorum checks or ties): term to
  4 December 2026, NN 4.4%, RN 4.2%, Wspólne Jutro 2.1%, Zieloni 1.3%, ex-SP 0.9%, ex-SLD 0.7%, ex-Wiosna 0.3%,
  ex-Nowoczesna and ex-iPL 0. Review the file when an MP changes party or club.
- **Seats taken up during the term** (branch `mandaty`, 11 December 2026; `sejmomat/mandates.py`, tests
  `tests/test_mandates.py`): `fetch_people` now keeps the API's `oathDate`, `mandateExpiryDate`, `inactiveCause` and
  `waiverDesc` (the reason in the Sejm's words, already gendered: "Zmarła", "Wybrany na posła do Parlamentu Europejskiego",
  "Utrata prawa wybieralności"). The API does not say who replaced whom: a successor is paired with an MP of their own
  constituency and 2023 list (`election.py`) whose mandate ended before their oath, earliest first; `SAME_DAY` settles
  vacancies of one list on one day (Meysztowicz/Kot; Kulpa and Romanowski follow from the dates). All 39 pairs checked
  against Polish Wikipedia. MP pages: one line in the header ("Mandat po: X (zmarł, 23 kwietnia 2026)" / "Mandat wygasł
  …: … Na to miejsce: Y."), the election tab names the predecessor, and an MP who died in office has a grey photo
  (`img.mp-photo.deceased`, `!important` over Neon's switch-on). `api/v1/mps/<id>.json` gains `mandate`. **Stream:** after a
  successor's intro a "Mandat po" pop-up for `PATH_SECONDS` (`Overlay.seat`: the predecessor's photo, grey if deceased,
  name, club, the reason, both dates), before the club path; fetched with the club history, now for every speaker.
- **Kompas sejmowy in the top bar, with AI explanations** (9 December 2026): "Kompas" is a top-level header item (no longer
  under Posłowie; the header's drawer breakpoint moved from 1500px to 1600px to fit it). Every question has a folded
  "Wyjaśnienie pytania" (badge AI) from `data/ai/kompas.json` (question id -> text; `kompas.explanations()`), written by
  Claude Sonnet subagents from the vote's title, the bill's AI summary or print, the amendment's text and, for the two
  veto overrides, the President's motion in `data/vetoes.json`: what the vote would change, what "Tak" means (a motion to
  reject, a veto), the authors' reasons; no result. The bill's own AI summary is shown only for a question without an explanation (the two overlapped). A new
  question in `data/kompas.json` needs its explanation added there too (the fold is just missing without it).
- **Kompas "Dla bezrobotnych"** (branch `claude/kompas-dla-bezrobotnych`, 9 December 2026): a fifth set, length 8 (share
  links `#k=8…`), every substantive vote of the term in date order (`kompas.long_set`): the vote on the whole of each law
  (the latest per bill; no resolutions, no first-reading rejections), every amendment and minority motion to the budget
  laws (text from the amendment, or read from the report print by `_item_text` where the parser found none), veto
  overrides unless the same law (by the vetoed law's full title) came back as a bill filed after the veto and was voted
  on again (out: 46-75, 48-8, 55-13), the Prime Minister's and cabinet's election, confidence and no-confidence motions
  (the Sejm's wording, `build.MOTIONS` note shown). 1,082 questions on 9 December 2026, no new AI text (the owner's
  wish): a bill's existing AI summary and main-set explanations still show. The Senate's 38 budget amendments are left
  out: their resolutions (919, 2103) are kept only as cover letters, so there is nothing to ask. Its own file
  `dane/kompas-bezrobotni.json` (1.3 MB, a superset of `dane/kompas.json`, so answers carry over), loaded only when
  picked (`data-src-long`). Its places are kept for good (17 December 2026, links number questions by place): the order
  as published then is frozen in `data/kompas_long_order.json` (never edit it), a bill voted on again keeps its place,
  a veto override no longer asked leaves an empty place (null in `long`), new questions come after
  (`kompas.ordered`, `tests/test_kompas_order.py`). Checked in Chromium: the reader's answers and every club's cell against the raw ballots,
  flipped questions included; a share link of all 1,082.
- **Kompas on the account** (branch `kompas-konto`, 10 December 2026): "Zapisz przez Google" on `kompas.html` signs in with
  the Sejmowa liga's Google login (`fantasy.php?a=login&back=kompas`, back to `kompas.html?konto=zapisz`, which returns the
  reader to their result) and keeps the answers on the account: `?a=kompas` (GET: user and saved copy; POST `{state}`,
  checked by `clean_kompas`, or `{state: null}` to remove) in its own file `kompas.json` in the fantasy data folder, removed
  with the account. Nothing is sent until the reader asks; after that every change is saved (1.5 s debounce, `keepalive` on
  leaving) and the newer copy (`state.t`) wins when the page opens; a fresh device signing in takes the account's copy.
  Share links never touch the account. "Usuń z konta" removes it there, the browser keeps its copy. Privacy page updated.
  **Explicit consent** (answers can show political views, GDPR art. 9(2)(a)): both save buttons open a box (what is kept,
  that it may show political views, withdrawal by "Usuń z konta") whose button stays off until ticked; the server starts
  keeping answers only with `consent: "kompas-1"` (`KOMPAS_CONSENT`, `CONSENT` in kompas.js) and records `{v, at}` with them.
  A consent given before signing in waits in sessionStorage `sejmomat-kompas-zgoda`. Removal withdraws it: saving again asks
  again. A new consent text needs a new version in both places.
- **Kompas after each sitting** (branch `kompas-posiedzenia`, 10 December 2026): `tools/kompas_sitting.py <N>` writes
  `data/kompas_sittings/<N>.json` from what sejmomat.pl publishes (no build needed, runs on the VPS): the sitting's contested
  whole-law votes (final on a law, veto, reject_bill; 30+ each side; one per bill), questions worded by Sonnet ("Tak" = for
  the law), club stances with the votes as the source of truth (positions and counts from the ballots, quotes only from MPs
  who voted with their club and spoke the same way, a second pass drops reasons that contradict the position). The build
  adds each file as a set whose length number is the sitting's (`#k=70YN…`; 10 and up never clash with 1-9); a vote already
  in the main set keeps its question. Sets under 5 questions need every answer. The bot (`kompas_loop`, every 30 min) drafts
  a set from noon the day after the sitting's last day (Sejm API `proceedings/N` dates, fetched with curl: the API resets
  urllib's connections) and posts it to #zatwierdzanie-ai; "Opublikuj" commits the file. `/kompas <N>` by hand. The JS and
  the set reach readers only after a rebuild (update.yml), not the quick publish. **Since 20 December 2026** a set is filled
  up to 30 questions (`TARGET`; 20 wanted, `MIN_QUESTIONS`) with the sitting's contested amendments, the Senate's and minority
  motions included: Sonnet weighs each text without the votes or its author, code picks (weight, then spread over bills and
  over different splits of the clubs); technical ones are never asked, so a thin sitting can stay under 20. Amendment
  questions show their author and the amendment's own text, and no reasons for the clubs. "Contested" counts abstentions
  (30+ votes outside the biggest camp). A published set keeps its questions' places (links number them), new ones follow.
  Saving to the account accepts these lengths too (`clean_kompas`: 1-9 or a sitting, 10-999).
- **The chamber as a vote** (`static/chamber.js`, styles `.chamber-*` in `static/style.css`, 4 December 2026): the seating
  plan (`dane/sala.json`) with each seat coloured by vote, a tooltip on hover, a click menu (za / przeciw / wstrz. /
  nie gł. / back; a sheet at the bottom on phones, where the plan is 760 px wide and scrolls), a group of seats lit.
  Used by "Co gdyby?" (above the club table, with a club / faction toolbar) and by **Przewiduj głosowanie**
  (`przewiduj.html`, `templates/predict.html`, `static/predict.js`, menu Ustawy): the upcoming sitting's items with a
  print (`predict.items`, AI summary, rule three fifths for a veto, else simple), MPs in office set by club, faction or
  seat, quick starts (coalition for / opposition against, everyone for); kept in localStorage `sejmomat-przewidywania`
  by root print and in a share link `#p=<root>.<run-length votes in MP id order>`, nothing sent. Once the bill's final
  vote is in the build (`predict.results`, the last 120 days) the page shows the real result, whether the predicted one
  matched, and the seats right among those predicted. `app.js` takes the first `.clubs-table` on a page as a vote's club
  table: other tables must not use that class (the factions table is `.fac-table`).
- **Bill posts on X, second look** (4 December 2026): both images a fixed 1200x1372 (each half of X's two-image layout),
  content centred; the footer names the law's own page ("sejmomat.pl/2704", printed, not linked); an "O czym jest ustawa"
  / "O czym był projekt" panel with the AI summary (whole sentences that fit) for every law that has one.
  `social.post_x_video` and `python -m sejmomat.social video FILE "text"` post a video (X's chunked upload); not run yet.
- **Stream, 4 December 2026:** the YouTube thumbnail is uploaded once per broadcast and picture (hash kept in
  `~/.cache/sejmomat-live-thumbs.json`; restarts had hit uploadRateLimitExceeded); the club path merges a club's rename into
  one row; Lewica red and Razem purple in the overlay; the chamber scene's legend lists every club by short code (KO, PiS,
  R+, PSL, NL, Konf., PL2050, Centrum, Razem, KKP, Dem., niez.).
- **MP tier list** (`tierlista.html`, menu Posłowie, 17 November 2026): `templates/tierlist.html`,
  `static/tierlist.js`, data `dane/tierlista.json` (the build: sitting MPs with club, district, voivodeship,
  birth date, terms since 1997). Categories renamed, recoloured, moved, added, removed (default S–F); MPs
  dragged (mouse at once, a finger after holding ~0.3 s so the page still scrolls) or tapped then a
  category; filters on the pool: clubs, voivodeships, districts (narrowed to the chosen voivodeships),
  any number of age ranges, terms (7+ in one), name search. Kept in localStorage `sejmomat-tierlista`
  (privacy page says so); a share link carries the list in `#t=` (base64url JSON), so nothing is sent; a
  list opened from a link is not saved over the reader's own until they change it. PNG drawn in the
  browser in the cards' style (photos `photo-mini`, which the Sejm's API allows for sejmomat.pl). Club
  colours: the `--c-*` variables of `.sala`, now also on `.tl`. Events `tierlist_export`, `tierlist_share`.

- **Discord server and bot** (branch `discord`, 4 December 2026): server "Sejmomat" laid out by
  `tools/discord/setup_server.py` (safe to rerun; rules in `tools/discord/zasady.md`, ids in `server.json`):
  roles, channels, Community mode, AutoMod, the rules and the ping-role picker. `tools/discord/bot.py`
  (systemd `sejmomat-discord` on the VPS, Nice=15, CPUQuota=50%, MemoryMax=1G; code in `/opt/sejmomat-discord`
  until the branch is merged, data and git in `/opt/sejmomat`; token and keys in `/etc/sejmomat-discord.env`):
  ping roles, the live indicator (channel name, "Streaming" status, a ping and a day's thread in #na-żywo, from
  `youtube-live.php`), and **AI summary requests**: the "Poproś o streszczenie AI" button on bill and print pages
  without one (`templates/_ai.html` ai_request, `static/ai-request.js`: proof of work, honeypot) posts to
  `server/ai-request.php` (only prints in the build's `api/v1/ai-eligible.json`, `build.ai_requestable`; 1 per bill
  and 5 a day per hashed address); the bot reads the queue every 5 min, posts bills to #zatwierdzanie-ai and
  #prośby-o-streszczenia (also `/streszczenie <druk>`, explained in a pinned note; the owner's `/generuj <druk>` skips the queue), writes a summary with `claude -p`
  (`tools/discord/summarize.py`, Sonnet, no tools) after the owner's "Generuj", held while the stream is live,
  and on "Opublikuj" commits it to `data/ai/bills.json` and pushes with a deploy key. Limits: 10 open, 20 new a
  day, 15 summaries a day. "Zablokuj" adds the print to `data/ai/blocked.json`.
  **Before a sitting** (28 December 2026; `tools/discord/sitting_ai.py`, tests `tests/test_sitting_ai.py`): from noon a
  week before a sitting and again the day before (a missed check is made on the next day), the bot takes the agenda from
  the Sejm's API, says in #zatwierdzanie-ai how many of its bills and motions have a summary, writes the missing ones and
  posts them for "Opublikuj"; `python tools/discord/sitting_ai.py` shows the same without writing. Every summary the bot
  writes is read a second time against up to 160,000 characters of the print (`summarize.check`, Opus) and its doubts
  stand above the buttons: on sitting 73's fourteen drafts it found one change told the wrong way round and lost
  conditions. `fetch` takes every print on the coming agenda (a government motion was stored only after its vote).
  **#sejmowa-liga:** every 15 min the bot reads `api/v1/fantasy/game.json`: a new kolejka (ping 🔔 Liga), a reminder
  24 h before squads lock, and when a kolejka's points turn final its best MP per position and the top 5 of
  `fantasy.php?a=board` (results of kolejki finished before the bot first ran are skipped).
- **Constituency maps** (branch `mapa-okregow`, 15 December 2026; `sejmomat/geo.py`, `templates/_map.html`,
  `static/map.js`, tests `tests/test_geo.py`): `okregi.html` has a map of the 41 constituencies, each a link, coloured by
  a measure picked above it (the list with most votes in 2023 in its club's colour, turnout, seats, eligible voters per
  seat; numbers in quintiles, seats in equal steps), Warszawa (19) and Łódź (9) enlarged in a corner; constituency pages
  a locator and, in "Miejscowości", the constituency with its powiats; MP pages a locator. Inline SVG, colours from the
  page's variables, so every theme and look works without the script. Shapes: `data/geo/okregi.json` (390 KB, the pages
  get 14 KB of it for the country), made locally by `python tools/geo.py fetch` (GUGiK's PRG powiat boundaries from its
  WFS into `cache/geo/`, 59 MB, a minute) and `build` (each of the 380 powiats and cities matched to its constituency by
  `data/districts.json`, stops on any unmatched; mapshaper via npx simplifies with shared borders kept and dissolves).
  Credit "Źródło: GUGiK" (method page and under the maps). Redo if the constituencies are redrawn.

Waiting on the owner:

- **Sejmowa liga setup** before launch: (1) Google Cloud Console → a project → OAuth consent screen
  (External, app name, support email, no scopes beyond openid) → Credentials → OAuth client ID (Web
  application), authorised redirect URI exactly `https://sejmomat.pl/srv/fantasy.php`; (2) hPanel → Emails →
  a mailbox such as `gra@sejmomat.pl`; (3) `domains/sejmomat.pl/fantasy-data/config.php` on the host:
  `<?php return ['google_id' => '…', 'google_secret' => '…', 'smtp_user' => 'gra@sejmomat.pl',
  'smtp_pass' => '…', 'from' => 'gra@sejmomat.pl', 'cron_key' => '<random>'];` (4) hPanel → Cron Jobs,
  hourly: `curl -s "https://sejmomat.pl/srv/fantasy.php?a=remind&key=<cron_key>"`. A newsletter:
  `curl -s -H 'Content-Type: application/json' -d '{"key":"…","subject":"…","text":"…"}' https://sejmomat.pl/srv/fantasy.php?a=newsletter`.

- **Posting day summaries** (no social media accounts yet) (`.github/workflows/social.yml`): to X
  and/or Bluesky, off until the repository variable `SOCIAL_AUTOPOST` is
  `true`; needs secrets `X_CLIENT_ID`, `X_CLIENT_SECRET`, `X_REFRESH_TOKEN`, `X_TOKEN_KEY`
  and/or `BLUESKY_HANDLE`, `BLUESKY_APP_PASSWORD` (the X API is paid per post: $0.015, $0.20 with a link).
  X (3 December 2026, signed in as @Sejmomat): OAuth 2.0, as new apps get no OAuth 1.0a keys. Each run
  refreshes once; X's new refresh token is kept encrypted (`X_TOKEN_KEY`) in `data/x_token.enc`, committed
  by the workflow, so runs must not go two ways at once (one branch, `concurrency: social`). The console's
  tokens lack `media.write`: a new login comes from a one-off PKCE script (Authorize on X, callback
  `http://127.0.0.1:8799/callback` registered on the app), which sets the three secrets; then delete
  `data/x_token.enc` so the new `X_REFRESH_TOKEN` is used. A manual run without "publish" checks the login
  (about $0.01) and only shows what would be posted.
  **A post per law decided** (3 December 2026; `social.bill_posts`, `card.bill_result` / `bill_clubs`, tests
  `tests/test_social_bills.py`): each law passed or rejected in the vote on the whole, rejected at first reading,
  or (no such vote) a run on the Senate's amendments; resolutions left out (mostly unanimous commemorations).
  Caption: result, the vote, "Poprawki: przyjęte N z M", the clubs' lines if they fit; two images in one post (the
  result with the adopted amendments and whose; each club's votes as a bar), drawn by the build for the days still
  young enough to post (`dane/podsumowania/glosowania/`, in `summaries.json` under each day's "bills"). Posted
  30 min after the law's last vote, 20 s apart, before the day's summary; recorded as "bill:<sitting>-<vote>".
  The workflow also runs after each data update (`workflow_run`). 19 November 2026 would have been 29 law posts.
  **Without the hosting** (21 December 2026; GitHub's runners could not reach sejmomat.pl now and then: 6 of 60 runs
  failed on reading `summaries.json`): update.yml keeps `api/v1/summaries.json` and `dane/podsumowania/` as the artifact
  "social" (7 days), and social.yml reads them from the update it follows (else the latest that went through) through
  `SOCIAL_SITE_DIR`; what is not there is fetched with retries (`social.RETRY_WAITS`, 30/90/180 s; once one address
  has used them up, the rest are tried once). Tests: `tests/test_social_fetch.py`.
- Scheduled data updates are paused until the date in the repository
  variable `PAUSE_SCHEDULED_UNTIL`.
- **Analytics** (GA4 `G-134T088FZ4`, repository variable `GA_MEASUREMENT_ID`, on since 18 October 2026):
  the build adds `<meta name="sejmomat-ga">`; after "Zgadzam się" `static/app.js` loads
  `static/analytics.js`, which loads GTM `GTM-K2WGG5LR`. GA configuration and event sending
  live in GTM; the page supplies consent, page context and `sejmomat_event` data-layer messages.
  Importable configuration and deployment notes: `analytics/gtm-container.json` and
  `analytics/README.md`; event audit: `analytics/EVENTS.md`.
  Consent v5 is required. Withdrawing it stops collection and removes GA cookies.
  Rebuild after deployment to refresh versioned script URLs. Use `?sm_debug=1` for DebugView.
  See `analytics/README.md` for the measurement plan. Register the parameter allowlists
  in `static/analytics.js` as event-scoped dimensions and custom metrics. Never send
  quiz answers, saved choices, private fields, full URLs or typed queries through smTrack.
  The privacy page promises: used only to improve the site, aggregate reports only, not sold or
  shared beyond Google, no ads or profiling (GTM disables Google Signals, ad personalisation and
  user-provided data collection; the page denies all advertising consent), kept 14 months:
  GA Admin → Data collection and modification → Data retention
  must be set to 14 months (GA's default is 2), and Google Signals left off.

Known gaps in the speeches:

- 25 spoken speeches (mostly the first sitting, November 2023) get no
  video clip: their times fall outside the day's listed video.
- Words that change inside (rolnik, rolniczy, rolnictwo) stay separate
  words in the clouds; only "-owy" adjectives join their noun.
