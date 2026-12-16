# The fetched data out of the repository: design

Status: proposal for the owner's review (16 December 2026). Nothing here is built yet.

Everything Sejmomat fetches from the Sejm is committed to this public repository: 969 MB in `data/`, about 10,600
files, growing with every sitting. This document proposes keeping that data in a database on the VPS instead, with
the repository holding the code, the database's structure and the data we write ourselves. It touches the build,
the workflows, the tests, the stream and the bot, so it is set out here before any code changes.

## 1. Why

1. **The repository is a bulk mirror of the Sejm's data.** Anyone can clone the whole term in one command: every
   print's text, every act, every transcript. The Sejm offers this data itself, but redistributing it in bulk is our
   choice, and it does not feel right to keep making it (the reasons are in 2.1).
2. **Size.** `data/` grows every sitting; importing the 7th to 9th terms (`docs/kadencje.md`, stage 5) would roughly
   quadruple it. Clones get slow; GitHub recommends keeping a repository under 1 GB, asks for those over 5 GB to
   be reduced, and refuses files over 100 MB.
3. **Tests that read the real data.** A few tests and the pull requests' site check read `data/`, so they depend on
   whatever data has arrived since the pull request was opened.
4. **One place for the data.** The site is built in two places today (GitHub Actions and the VPS, `tools/vps/site.sh`),
   each from its own checkout. A single database on the VPS removes the question of which copy is current.

## 2. What is true today

Checked on 16 December 2026.

### 2.1 The Sejm's API and the law

- **The API needs no key.** `sejmomat/api.py` sends only a User-Agent, and a request with no key at all returns the
  MP list and a sitting's votes. Its documentation (api.sejm.gov.pl) mentions no registration, key, licence or terms
  of use. So the repository does not let anyone around a sign-up; it saves them the downloading.
- **The law, as we understand it (not legal advice):** legal acts, official documents and official materials are
  exempt from copyright (copyright act, art. 4), and the act of 11 August 2021 on open data and the re-use of public
  sector information encourages their re-use. Prints, transcripts, votes and acts are such documents. Two edge cases:
  MP photos (the Sejm allows our use, CLAUDE.md) and MPs' personal data such as education and birth dates (public as
  it concerns their office, but GDPR still governs how it is used). A question to the Sejm's Chancellery would settle
  any doubt; the proposal below does not depend on the answer.

### 2.2 What `data/` holds

| Kind | Files | Size | Made by |
|---|---|---|---|
| Fetched from the Sejm | `prints/` (texts of 3,489 prints, with OCR), `acts/` (acts in force, ELI), `speeches/` (215 days of transcripts), `passed/`, `votings/`, `questions.json`, `committee_sittings.json`, `committees.json`, `vetoes.json` (OCR), `processes.json`, `proceedings.json`, `mps.json`, `clubs.json`, `past_terms.json`, `rcl.json`, `consultations.json` | ~965 MB | `python -m sejmomat fetch` |
| Read once from other sources, by hand or by a local tool | `schools.json` (the Sejm's MP pages, in a browser), `survey.json` (consultation PDFs saved by hand), `election_2023.json` (PKW), `geo/` (GUGiK), `districts.json` (Wikipedia), `seating.json` (the Chancellery's plan) | ~1 MB | `sejmomat.schools`, `sejmomat.survey`, `tools/pkw.py`, `tools/geo.py`, `tools/districts.py`, `tools/seating.py` |
| Written by us | `ai/` (AI summaries, Kompas explanations, blocked prints), `kompas.json`, `kompas_sittings/`, `parties.json`, `gov_parties.json`, `cannot_vote.json`, `interests.json`, `tags.json`, `posts_order.json` | ~0.8 MB | by hand, Claude subagents, the Discord bot |
| Workflow state | `social.json` (what was posted), `x_token.enc` (X's login, encrypted) | 8 KB | the social workflows |

Some of the fetched data is slow or impossible to fetch again: the first full committee check took 5.5 hours, the
transcripts of the whole term are a large download, OCR of scanned prints and vetoes runs once per document, and
`schools.json` and `survey.json` were collected by hand. Whatever replaces git must be backed up.

### 2.3 What the site publishes anyway

The built site publishes 130 MB in `api/v1/` (every vote with every MP's ballot, MPs, bills, prints' metadata) and
271 MB in `dane/` (every speech, 140 MB; debates, 104 MB; ballots by sitting; questions). The browser scripts load
these files, and `api.html` offers the API to others. Moving the data out of git does not stop anyone collecting
these; it stops the repository being a second, more complete copy. What is only in the repository today is the
texts: prints (524 MB), acts (260 MB) and passed laws (23 MB). Whether the site should keep publishing its bulk API
is a separate question (8, question 4).

### 2.4 Who reads `data/`

- **The build:** `update.yml` on GitHub (fetch, commit to `main`, build, check, upload) and `tools/vps/site.sh` on the
  VPS (the same, every 10 minutes, with its own checkout). 92 of the 630 commits on `main` are data updates.
- **Tests:** `test_votes.py` (the browser's vote rule against every vote of the term), `test_election.py`,
  `test_geo.py`, `test_live_ai.py`; and `tests.yml`'s site job, which builds the whole site from `data/`.
- **The stream** (`tools/livestream.py`, `tools/live_ai.py`) on the VPS reads prints, the agenda, speeches, MPs, the
  seating plan and the AI summaries from its checkout, pulled every 10 minutes.
- **The Discord bot** commits `data/ai/bills.json` and `data/kompas_sittings/` and pushes them.
- **The social workflows** read and commit `social.json` and `x_token.enc` in sparse checkouts.
- **Local tools:** `sejmomat.posts`, `tools/clips.py`, `tools/kompas_sitting.py` (which reads the published site).

### 2.5 Readers' data

League accounts, email addresses, Kompas answers kept on accounts, speedrun results and the hashed addresses of AI
requests are not in the repository: the PHP scripts keep them in JSON files with file locks on Hostinger, outside the
web root. They are the most private data the site holds.

### 2.6 The history

Everything committed so far stays in git's history, in every clone and every fork, whatever happens to `data/` now.
Removing it means rewriting `main`'s history and force-pushing it: every clone and open branch must be made again,
and GitHub keeps old commits reachable through pull request refs until its support purges them; forks keep theirs.
It is worth doing only if there were a legal reason to; the concern in section 1 is about what we offer from now on.

## 3. Proposal in short

1. **The fetched data** (the first row of 2.2) moves into a database on the VPS, filled by `site.sh`'s fetch. The
   repository keeps the database's structure (a schema and its migrations) and no fetched data.
2. **What we write ourselves** (the third row) stays in git: it is small, and reviewing it as commits is how the AI
   summaries and Kompas sets are approved. **What was read once by hand** (the second row) stays too: it is small,
   could not be fetched again by a script, and git is its backup.
3. **The build runs only on the VPS** (`site.sh`, already in place). `update.yml` stops fetching and building.
4. **Tests and pull requests** use a small sample dataset committed under `tests/`; the full checks on the real data
   run on the VPS before every upload.
5. **Readers' data** moves from JSON files to the hosting's MySQL, separately and first.

## 4. The database

**SQLite on the VPS**, in WAL mode, rather than a database server:

- one writer (the fetch in `site.sh`) and a few readers (the build, the stream, local tools on the VPS), which WAL
  handles without blocking;
- no server to run, secure or upgrade beside the stream; a backup is a file (`sqlite3 .backup`);
- the same file can be copied to a laptop to build or investigate locally.

PostgreSQL would be the choice if something on another machine had to query it live, or if several processes wrote
at once. Neither is planned; moving from SQLite to PostgreSQL later is a contained change behind the data layer (5).

**Contents.** One table per kind of record (sittings, votes, ballots, MPs, clubs and memberships, prints and their
text, processes, acts, speeches, committees and meetings, questions, vetoes), with the term in every key, as
`docs/kadencje.md` requires. Long texts (prints, acts, transcripts) as text columns. The structure lives in the
repository (`sejmomat/schema.sql` and numbered migrations), so the site can be set up on another server from
the repository and a fresh fetch.

**Backups.** A nightly copy off the VPS (Hostinger's storage, or any private storage the owner prefers), keeping
the last 7 days and one a month. A weekly check restores the latest copy and builds from it.

## 5. The data layer

Today every module opens its JSON file itself (`model.py`, `committees.py`, `speeches.py`, …). A data layer
(`sejmomat/store.py`) comes first, with functions returning what the modules use now. At first it reads the JSON
files, so nothing changes and the move can be checked: the site built before and after compared file by file
(`diff -rq`). Then the same functions read the database, checked the same way. With the layer in place, a page can
ask for only what it needs, which is what keeps memory in hand once several terms are loaded (`docs/kadencje.md`).

## 6. Build, tests and pull requests

- **The build** runs in `site.sh` on the VPS, as now: fetch into the database, build, check, upload. Its checks
  before upload grow to all of what `tests.yml`'s site job runs today: `check_site.py`, `check_data.py --against`
  the published site, `check_pages.js`, and the vote-rule check of `test_votes.py` over every vote. A failed check
  stops the upload and the site keeps the last good build (`site.sh` already does this for the data check).
- **A sample dataset** under `tests/sample/`: a few sittings, their votes and ballots, the MPs and clubs in them, a
  few prints with their bills, speeches and committee meetings, made from the database by a script
  (`tools/sample_data.py`) and committed. It is public data, small enough not to matter (a few MB).
- **Tests** that read `data/` use the sample instead.
- **Pull requests:** `tests.yml`'s site job builds the site from the sample and runs the same checks on it. That is
  fast (seconds rather than minutes), but it sees only the pages the sample has; a change that breaks a page only
  the real data produces is caught on the VPS before upload, after the merge. That is the main trade-off: such a
  break no longer reaches readers, but it is found after the merge rather than before.
- **Reproducing a build:** today a commit holds both code and data. Afterwards a build is the code's commit plus the
  database at a moment; `site.sh` logs both (the commit and the database's last fetch), and the backups allow going
  back a week.

## 7. The rest

- **The stream** reads the database on the same machine instead of its checkout's `data/`; the 10-minute pull stays
  for code and the files we write.
- **The Discord bot** keeps committing AI summaries and Kompas sets: they are ours and stay in git.
- **The social workflows** keep `social.json` and `x_token.enc` for now. The token is encrypted, but the encrypted
  file is public for good; moving the posting to the VPS (token in a file there) would end that (8, question 6).
- **`update.yml`** keeps only what does not need data, or is retired; the quick publish (`assets.yml`) is unchanged.
- **The VPS becomes the one machine the site's updates depend on.** If it is down, the site stays up (Hostinger
  serves the last build) but is not updated. The stream already depends on it, and `site.sh` already runs at idle
  priority so the stream comes first.
- **Readers' data:** `fantasy.php`, `speedrun.php` and `ai-request.php` move from JSON files to the hosting's MySQL,
  with tables created by the scripts and `tests/test_server.py` run against a local MySQL or SQLite. Independent of
  the rest, and the most private data, so done first.

## 8. Questions for the owner

1. Agree to move the fetched data out of the repository?
2. SQLite on the VPS (proposed), or PostgreSQL?
3. Retire `update.yml`'s fetch and build, or keep it as a fallback while the VPS is down? A fallback needs the data
   on GitHub, which is what this removes.
4. Keep publishing the bulk API (`api/v1/`, `dane/`)? The site's scripts need `dane/`; `api/v1/` is offered to
   others.
5. Rewrite the repository's history to remove the data already committed (2.6)?
6. Move the social posting and X's token to the VPS?
7. Where should the backups go?

## 9. Stages

Each stage leaves the site working and is checked before the next.

1. **Readers' data to MySQL** (7). Independent; checked by `tests/test_server.py`.
2. **The data layer** reading the JSON files (5). Checked by building before and after: no file differs.
3. **The database:** schema, an import from `data/`, `site.sh` fetching into it, the data layer reading it. Checked
   the same way; the stream switched to it on a day with no sitting.
4. **Sample dataset and tests** (6): tests and the pull requests' site job on the sample, the full checks in
   `site.sh`.
5. **The switch:** `update.yml` stops fetching and building, the fetched files are removed from `data/` and added to
   `.gitignore`, backups running and restored once.
6. **Earlier terms** (`docs/kadencje.md`, stage 5) imported straight into the database, never into git.
7. **History** (question 5), only if the owner decides so.

Stages 2 to 5 should come before the earlier terms are imported, so the 7th to 9th terms are never committed.
