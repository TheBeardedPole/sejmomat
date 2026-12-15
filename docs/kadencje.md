# Many terms of the Sejm: design

Status: proposal for the owner's review (15 December 2026). Nothing here is built yet.

Sejmomat covers one term, the 10th (from 13 November 2023), and assumes it everywhere: in its addresses, its data
folder, its build, its API, what readers' browsers keep and what the server keeps. The 11th term starts after the
election of autumn 2027, and we also want the earlier terms (7th to 9th, 2011–2023) on the site. This document sets
out how, before any code changes, since it touches every part of the site.

Decisions already taken (15 December 2026): MPs get name addresses (`posel/andrzej-adamczyk.html`); a term's records
live under `kadencja/<n>/`; clubs are per term (reasons in "Clubs"); the 7th to 9th terms are imported.

## 1. What the Sejm's API does

Checked against the API on 15 December 2026:

- **MP ids are given out again each term, in alphabetical order.** Id 1 is Andrzej Adamczyk in the 9th and the
  10th term by chance; of the 475 ids used in both terms, 12 belong to the same person (Piotr Adamowicz was 3, is 2).
  In the 11th term nearly every `posel/N.html` would be someone else.
- **Sittings, votes and prints are numbered from 1 each term.** The 9th term has a vote 1-1 and a print 1 of its
  own, so `glosowanie/70-25.html`, `druk/3278.html`, `ustawa/3278.html` and the stream's short link
  `sejmomat.pl/3278` stop being unique once the 11th term gets that far.
- **No id follows a person across terms.** The site matches people by name and birth date today
  (`data/past_terms.json`, "Kadencje" on MP pages).
- **Club ids are per term, and the same id can name a different body.** The same party is `PO` in the 7th term,
  `PO-KO` in the 8th and `KO` in the 9th and 10th; `Polska2050` was a small koło in the 9th term and is a coalition
  club in the 10th; the 10th term's `PSL-TD` continues the 9th's `KP`.
- **Earlier terms are complete.** The 7th, 8th and 9th terms have MPs (517, 505, 475), clubs, votes (168, 179, 177
  voting days), prints, interpellations, committees and, at least for the 7th, transcripts. What each term lacks is
  checked when it is imported (stage 5).

## 2. Rules

1. **An address never changes meaning.** Once published, an address shows the same thing for good. When a thing
   moves, its old address redirects (HTTP 301) to the new one. Nothing is reused.
2. **A number from the API appears in an address only with its term.** `kadencja/10/glosowanie/70-25.html`, never a
   bare `glosowanie/70-25.html` for a new term.
3. **Something that lasts beyond a term has an address without a term:** a person, a constituency, a topic.
4. **A page that means "now" follows the current term:** the home page, `poslowie.html`, `ostatnie-posiedzenie.html`,
   `nadchodzace-posiedzenie.html`. Such a page says which term it shows.
5. **Today's addresses keep working.** Each one redirects to its new address, so links in posts, videos, chats and
   search results keep working.

## 3. What lasts and what belongs to a term

### People

One page per person, at `posel/<slug>.html`: their current or latest term first, then each earlier term (votes,
speeches, questions, committees, clubs), and the elections they stood in.

- **The slug** is the name in lower case, without diacritics, words joined by hyphens: `andrzej-adamczyk`,
  `anna-maria-zukowska`, `dorota-arciszewska-mielewczyk`. Two people of the same name: the later one adds their
  birth year (`jan-kowalski-1971`). No two MPs of the 10th term share a name; the earlier terms are checked when
  imported.
- **A slug is given once and never changes.** `data/people.json` keeps the register: slug → name, birth date, and the
  API id in each term (`{"andrzej-adamczyk": {"name": …, "born": "1959-01-04", "terms": {"9": 1, "10": 1}}}`).
  The build reads ids through it and never makes a slug up on its own: a new MP is added to the register by `fetch`,
  and a clash stops the build until it is settled by hand.
- **A changed name** (marriage) keeps the slug the person was first given. If the old name is misleading, a new slug is
  added and the old one redirects to it.
- **Matching people across terms** is by name and birth date, as `past_terms.json` does now, plus a list of
  exceptions kept by hand for a changed surname. Every match across terms is printed at import for checking.
- The term-specific view of an MP is a section of the person's page (`posel/andrzej-adamczyk.html#kadencja-9`), not a
  page of its own: one address per person is what readers share. If a term's section grows too large for one page,
  it can move to `kadencja/9/posel/andrzej-adamczyk.html` later without breaking anything.
- Photos: the Sejm's photo service is per term (`term{n}/MP/{id}/photo`); a person's page uses the photo of their
  latest term.

### Clubs: per term

Each term's clubs get their own pages, `kadencja/10/klub/KO.html`, and a club page shows only that term. Reasons:

- **The API's ids are per term** and do not line up (PO → PO-KO → KO; KP → PSL-TD), and an id can come back meaning
  another body (Polska2050). A lasting club page would need a judgement by hand on which clubs are "the same", and
  each such judgement can be argued with.
- **Every figure on a club page is a term's figure:** members, cohesion, breaks of the line, the coalition or
  opposition side, the seating. The same name was in government in one term and in opposition in the next (PiS in
  the 9th and 10th); a page mixing terms mixes those roles.
- **The site's club rules are per term already in spirit:** `sejmomat/clubs.py` holds the 10th term's coalition and
  Sejmdle's left-to-right order (`COALITION`, `AXIS`), which become tables by term.
- **What a reader wants across terms** ("PiS over the years") can come later as a small lineage page that links
  each term's club pages, with a line by hand per club ("continues: KP, 9th term"). It adds a page without changing
  any per-term page, so leaving it for later costs nothing.

Colours stay by id across terms (`KO` is orange in any term); a term's own ids get colours in `clubs.py` as they are
imported.

### Constituencies: lasting

`okreg/<n>.html` (1–41) stays: the constituencies are set by the Electoral Code, and their areas have been the same
in every election of the terms we import. A constituency's page shows each election (2011, 2015, 2019, 2023, 2027)
with its number of seats, and the MPs of each term. The number of seats is per election (the code can move seats
between constituencies), and if the areas are ever redrawn, the page states from which election an area applies.

### The rest

| Kind | Lasting or per term | New address |
|---|---|---|
| Person | lasting | `posel/<slug>.html` |
| Constituency | lasting | `okreg/<n>.html` |
| Topic (`data/tags.json`) | lasting | `temat/<slug>.html`, listing bills of every term |
| Club | per term | `kadencja/<n>/klub/<id>.html` |
| Sitting | per term | `kadencja/<n>/posiedzenie/<s>.html` |
| Vote | per term | `kadencja/<n>/glosowanie/<s>-<v>.html` |
| Print | per term | `kadencja/<n>/druk/<print>.html` |
| Bill | per term | `kadencja/<n>/ustawa/<root print>.html` |
| Amendments of a report | per term | `kadencja/<n>/poprawki/<print>.html` |
| Veto | per term | `kadencja/<n>/weto/<print>.html` |
| Committee | per term (codes come back with other members and remits) | `kadencja/<n>/komisja/<code>.html` |
| Lists and rankings (votes, bills, amendments, vetoes, interpellations, stats, clubs, committees, sittings, Co gdyby?) | per term | `kadencja/<n>/<page>.html`; the unprefixed page is the current term's |
| Kompas | per term (questions are votes) | `kadencja/<n>/kompas.html`; `kompas.html` is the current term's |
| Sejmdle, Sejmowa liga, Przewiduj, live vote, timetable, transmissions | current term only | as now |

A law outlives its term, but its page is the bill's record in the Sejm, so it is per term. Where a later term amends
a law, the act (ELI address) links the two, as part of the "after the Sejm" work.

## 4. Today's addresses

Every page address of the 10th term redirects once, permanently:

| Today | Redirects to |
|---|---|
| `posel/<id>.html` | `posel/<slug>.html`, from a fixed map of the 10th term's 499 ids written by the build into `.htaccess` |
| `glosowanie/…`, `posiedzenie/…`, `druk/…`, `ustawa/…`, `poprawki/…`, `weto/…`, `komisja/…`, `klub/…` | the same path under `kadencja/10/` (one rewrite rule each) |
| `en/…` of all the above | the same under `en/` |
| short links `sejmomat.pl/<print>` | `kadencja/10/druk/<print>.html` until the 11th term starts, then the 11th's; `sejmomat.pl/10/<print>` always the 10th's (see below) |

The short links are said on the stream and printed on post images, where a term would cost room. They are best left
meaning "this term's print", and the images and descriptions made from now on print the longer form
(`sejmomat.pl/10/3278`), so they stay right after the change.

Redirects are tested by a script that requests every old address of a build and checks where it lands.

The rewrite is done before the 11th term, as soon as the person pages exist (stage 2): every link shared until then
adds to what has to redirect. The redirects stay for good.

## 5. The change of term (autumn 2027)

- **Election day to the first sitting** (up to 30 days): the 10th term is still current. The MPs elected have no API
  ids until the new term's data appears; the election results (PKW) show on constituency pages and on the pages of
  those already in the register (re-elected MPs).
- **When the 11th term's MPs appear in the API**, `fetch` adds them to the register (new slugs; re-elected MPs keep
  theirs) and the site switches its current term (`config.CURRENT_TERM`) once the first sitting has opened. The
  "now" pages, Sejmdle and the stream move with it.
- **The 10th term is closed**: its data is complete and only rebuilt.
- A test run of the change on the 9th → 10th change (stage 5) is the rehearsal.

## 6. Data

### Layout

```
data/
  people.json                  the person register (lasting)
  districts.json, …            lasting data
  kadencja/7/ … kadencja/11/   one folder per term: mps.json, clubs.json, votings/, prints/, speeches/,
                               questions.json, committees.json, processes.json, proceedings.json, …
  ai/                          AI summaries, keyed "<term>/<root print>" (today: "<root print>")
```

`past_terms.json` is replaced by the register. `config.TERM` becomes `CURRENT_TERM`, and every module that reads a
term's data takes the term as an argument (`model.load(term)`, `speeches.load(term)`, …). About 40 places in
`sejmomat/` and `tools/` read `TERM` today.

Hand-kept data keyed by the 10th term's numbers moves into its term or gains the term: `tags.json` (bills by root
print, votes by "S-N"), `kompas.json` and `kompas_sittings/` (votes), `cannot_vote.json`, `parties.json`,
`seating.json` (MP ids), `posts_order.json` and `social.json` (MP ids, "bill:S-N"), `ai/bills.json` and
`ai/kompas.json`, `vetoes.json`. Each is converted once by a script, checked by a build compared with the one
before.

## 7. The build

- Pages are written term by term; lasting pages (people, constituencies, topics) after, from what each term leaves
  behind (per person: their rows per term).
- A closed term's pages change only when the templates do. A full build of four terms is likely 6–10 minutes (today
  ~2 minutes for one); if it is too slow, a closed term's pages are reused when neither its data nor the templates
  changed (a stamp per term).
- The upload already sends only files that changed.
- Before and after each stage the build is compared with the one before, file by file, as for the build refactors
  (#32, #33): the only differences must be the ones intended.

## 8. The API

- `api/v1/` stays the 10th term's, as it is, for anyone using it.
- `api/v2/` has the term in its paths: `api/v2/kadencja/<n>/mps.json`, `…/glosowania/<s>.json`, `…/druki/<n>.json`,
  and lasting `api/v2/osoby/<slug>.json`. `api.html` documents both.
- `api/v1/` gets a note that it ends with the 10th term.

## 9. What readers' browsers keep

| Kept | Holds | Change |
|---|---|---|
| `sejmomat-tierlista`, `#t=` | MP ids | person slugs; a list with numbers is read as the 10th term's once and saved again |
| `sejmomat-kompas`, `#k=` | answers by question set; a sitting's set is `#k=70…` | the term in the set (`#k=10:70…`); old links read as the 10th term |
| `sejmomat-przewidywania`, `#p=` | by root print; votes in MP id order | the term in the key and in the link |
| `sejmomat-ai-prosby` | prints asked for | the term in the key |
| `compare` (`?fa=&fb=`) | MP ids | slugs, numbers read as the 10th term |
| `sejmomat-interests`, theme, style, consent, … | no ids | nothing |

Each script reads the old form for good (a link shared today must still open), and writes the new one.

## 10. The server and the tools

- **Sejmowa liga** (`server/fantasy.php`): squads hold MP ids. A season ends with its term; the 11th term starts a new
  season with the new ids, and a finished season's tables stay readable. The kolejki are keyed by date already.
- **Twarze w minutę** (`server/speedrun.php`): deals from the current term's MPs; leaderboards keep names, not ids.
- **AI summary requests** (`server/ai-request.php`, the Discord bot): print numbers gain the term.
- **The stream** (`tools/livestream.py` and its modules), clips, posts, `tools/photos.py`: read the current term from
  the config instead of `TERM = 10` in place.
- **Sejmdle**: its daily games use the current term. A day before the change keeps the term it was played in (its
  archive picks the term by date).

## 11. Stages

Each stage is its own pull request (or a few), each checked by a build compared with the one before.

1. **Person register.** `data/people.json` for the 10th term, written from `mps.json`, and the build reading MP
   ids through it. No address changes yet; the build is identical.
2. **Person pages at name addresses**, `posel/<id>.html` redirecting to them, links across the site, the API's
   `mps/<id>.json` unchanged. Browser state that holds MP ids learns slugs.
3. **Term in the addresses of term records** (`kadencja/10/…`) with redirects, and the "now" pages saying which
   term they show. Short links and printed addresses in their longer form.
4. **Data and build by term:** `data/kadencja/10/`, `CURRENT_TERM`, modules taking the term, hand-kept data converted,
   `clubs.py` by term, `api/v2`. The 10th term's pages identical to stage 3.
5. **Import the 9th term:** fetch it, match its people (check every match), its clubs and colours, then measure the
   build (memory, time) and the repository. Rehearse the change of term on 9 → 10.
6. **Import the 8th and 7th terms**, the same way.
7. **Ready for the 11th term** by September 2027: the change of term tested on a copy, the "after the election" view
   of constituency pages, the stream and the league's new season.

Stages 1–3 change what readers see the least and fix the addresses early; stage 4 is the largest change in the code.

## 12. Open questions

- Lineage of clubs across terms (a page linking a party's clubs over the terms): later, and only if readers ask.
- The term before the 7th: the API's data starts with the 7th term for votes; earlier terms would come from other
  sources, if ever.
- The Senate's terms, if the "after the Sejm" work adds senators: the same rules (`senat/kadencja/<n>/…`).
- How a person page shows a member of the government who is not an MP (ministers from outside the Sejm appear in
  speeches today): their own register entries, or left out.
