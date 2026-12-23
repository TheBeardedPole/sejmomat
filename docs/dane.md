# Keeping the Sejm's data off GitHub: design

Status: proposal for the owner's approval (16 December 2026). Nothing here is built yet.

Part A is for the owner: what changes, what we have decided and why, and the one thing we need from you. Part B is
the technical detail for whoever builds it.

# Part A: for the owner

## What this is about

Everything Sejmomat downloads from the Sejm (votes, bills, the full text of every print and act, every speech) is
stored in the project's public GitHub repository: almost 1 GB, and growing with every sitting. Anyone can download
all of it in one go from there. We propose keeping that data on our own server instead (the one that already runs
the live stream), in a database, so that the GitHub repository holds only the site's code and the small amount of
text we write ourselves.

## Why

1. **GitHub has become a bulk copy of the Sejm's data.** Offering it all in one download from our repository is our
   choice, and not one we want to keep making.
2. **It is getting too big.** Adding the earlier terms of the Sejm (planned in `docs/kadencje.md`) would make it about
   four times bigger. GitHub recommends keeping a repository under 1 GB and asks for anything over 5 GB to be reduced.
3. **Checks depend on whatever data arrived last.** Some of the automatic checks on proposed changes read the real
   data, so they can fail because of new data rather than because of the change.
4. **One copy instead of two.** Today the site can be rebuilt both on GitHub and on our server, each with its own
   copy of the data. One copy on the server removes any doubt about which is current.

## What changes and what does not

- **Readers see no difference.** The site stays on Hostinger, looks and works the same, and still updates on sitting
  days.
- **Updates come from our server instead of GitHub.** The server already has everything needed to fetch, build and
  upload the site (`tools/vps/site.sh`); GitHub's automatic update is switched off once the server has taken over.
- **No new cost.** The database is a single file on the server we already have. Its backups go to the website's
  Hostinger account, in a folder outside the site's public folder (so nobody can download them), within the
  account's storage limit: a backup of the site's data is part of the website. They come to about 3 GB a year
  (one copy is about 150 MB compressed).
- **If the server is down, the site stays up** (Hostinger keeps showing the last version), and an emergency update
  can be started from GitHub with one click until the server is back (see "How we keep it safe").

## What the database adds

Compared with keeping the same data as files:

- **Records are linked, and broken links are refused.** Every vote is tied to its sitting, every ballot to an MP,
  every speech to its speaker and bill. The database refuses to store a ballot for an MP it does not know or a vote
  for a sitting that does not exist, so a faulty download is stopped when it arrives, not found later.
- **One person across all terms.** An MP who served in several terms is one record, with each term's entries
  pointing to it. "Everything this person did in Parliament" becomes a single question to the database.
- **Updates are all or nothing.** If a download fails halfway (the Sejm's servers time out now and then), the
  database keeps the data as it was before; with files, some are updated and some are not.
- **Nothing reads a half-finished update.** The live stream reads the data while updates arrive; the database
  always shows it either the old version or the new one, never a mix.
- **Fast lookups.** Finding one MP's speeches means reading all 215 days of transcripts today; the database finds
  them at once. This matters most for the live stream, the Discord bot and the earlier terms, which multiply the data.
- **Search through every speech and bill.** SQLite has full-text search built in: "who spoke about hospitals, and
  when" across every term, with Polish word forms joined (the dictionary forms the word clouds already use).
- **Any question about the data is one query.** "How often did this club split on budget votes?" can be answered
  with a single query, in free tools such as DB Browser for SQLite, without writing a program first.
- **One file instead of 10,600.** Copying, backing up and restoring the data is copying one file.
- **The data's structure is written down in one place.** Every kind of record, its fields and how they connect are
  described in the database's structure, which also lives on GitHub; today that knowledge is spread through the code.

## What it means for the earlier terms

We plan to add the 7th, 8th and 9th terms of the Sejm (`docs/kadencje.md`), and later the 11th. The database helps
there most:

- **One record per person, linked to every term they served.** Each term gives an MP a new number in the Sejm's
  data, so the same person is a different number in each term. In the database every term's entry points to one
  person, and their page (`posel/andrzej-adamczyk.html`) is one question: everything this person did, in every term.
- **The earlier terms never go onto GitHub.** They are imported straight into the database, so the repository does
  not grow fourfold.
- **No reorganising of files by term.** The terms plan would move all the data into a folder per term; in the
  database each record simply carries its term, and the work of moving files goes away.
- **Pages that span terms stay cheap to build.** A person's or a constituency's page needs a little of each term;
  the database hands over just that, instead of the build holding four terms in memory at once (the main risk the
  terms plan names).
- **Our own lists are checked against the data.** The topic tags, Kompas questions and party groupings point at
  votes, bills and MPs by number; once loaded into the database, a pointer to something that does not exist is
  refused rather than silently ignored.

The list of people's page addresses (each person's name address, given once and never changed) is something we
decide ourselves, so it stays on GitHub with our other own text and is loaded into the database from there.

## How we keep it safe

Each risk of keeping the data on our own server has a safeguard:

- **Every change to the Sejm's data is recorded, for good.** When an update changes a record (a vote's count, a
  bill's title), the database keeps the earlier version with the date of the change. Any record can be looked at as
  it was on any day, and nothing is ever lost by an update. A short report of each day's changes goes to the
  Discord server.
- **Backups every night, in a second place, tested automatically.** A copy goes to the website's Hostinger account,
  outside the public folder, every night (a week of daily copies, one a month kept). Once a week the server restores the latest copy and builds the
  site from it; if that fails, the Discord server is told at once.
- **An emergency update from GitHub.** If our server is down, one click on GitHub ("Aktualizacja awaryjna") takes the
  latest backup, fetches what is new from the Sejm, builds the site and uploads it, with the same checks as always.
  When the server is back it fetches everything since its last run, so nothing is missed.
- **Proposed changes are checked on the real data before they are merged.** GitHub checks them quickly on a small
  sample; our server also builds each one with the full data and reports the result on the proposed change. Only
  changes from people we trust are built there, since building runs their code.
- **Nothing the Sejm sends is lost.** Each record keeps the Sejm's answer exactly as received. When the Sejm adds a
  new piece of information, the daily report says so, and we can start using it, including for everything already
  stored.
- **One update at a time.** Everything that writes to the database goes through the one update process, which runs
  one at a time, so two jobs can never write over each other.

## What we give up

What remains after the safeguards above:

- **A large one-off change to the code.** Every part of the site that reads the data has to be moved over, in steps,
  each checked to produce exactly the same site.
- **On sitting days, the real-data check of a proposed change can wait several hours,** because the live stream
  comes first on the server.
- **Adding a new kind of data needs a little SQL**, the language databases are queried in, in one file. The rest of
  the code does not change.

## Moving the data over safely

The riskiest moment is the move itself: everything we hold today has to arrive in the database, complete, before
anything is taken away. How each danger is handled:

- **Data left behind in the move.** The move copies our existing files into the database; it never downloads them
  again from the Sejm, because some of what we hold the Sejm no longer gives out (the timetables of past sittings)
  or took hours to make (text read from scanned documents). It is then checked three ways: every record counted in
  the files and in the database; the database turned back into the original files and compared with them; and the
  whole site built from the database compared with the site built from the files, page by page. The move is done
  when all three match exactly.
- **An empty or half-filled database going live.** A new, empty database would fetch only the last few sittings,
  and a site built from it would lose almost everything. Two guards stop that: the server refuses to build from a
  database not marked as fully moved, and the check before every upload (already running) refuses any site that
  would lose a sitting, an MP or a bill that readers can see now.
- **Two copies drifting apart while both run.** For a while GitHub and the server both fetch the data. Every day
  the server compares the two; the switch happens only after they have matched through at least two sitting weeks.
- **The move failing halfway.** It runs as one all-or-nothing step and can be started again from scratch at any
  time.
- **Removing the files too early.** The files leave GitHub last, only after the switch has run without problems
  and a backup has been restored successfully. Even then they stay in GitHub's history, marked, so the move can be
  done again from them.
- **Needing to go back.** Until the files are removed, going back is one setting: the site reads the files again and
  GitHub's update is switched back on.
- **Bad timing.** The switch happens on a day with no sitting, when nothing new arrives and the live stream is off.

## What we have decided, and why

| Decision | Why |
|---|---|
| The data goes into **SQLite**, a database kept as one file on the server | Nothing else needs to run or be maintained beside the stream; backing it up is copying a file. A bigger database system (PostgreSQL) is only worth it if several machines needed the data at once, and none do. |
| **The register of people's page addresses stays on GitHub** and is loaded into the database | Each person's address is given once and must never change; it is our decision, not the Sejm's data, and GitHub keeps its full history. |
| **Text we write ourselves stays on GitHub**: AI summaries, Kompas questions, party groupings, the seating plan and similar | It is small, and it is approved by reviewing changes on GitHub (the Discord bot's "Opublikuj" works this way). Moving it would lose that. |
| **Data collected once by hand stays on GitHub**: MPs' education, consultation results | It is small and cannot be downloaded again automatically, so GitHub is its safest copy. |
| **A fresh copy of the code fetches only the last few sittings**; commands fetch more by period or term | The code is the source of sejmomat.pl, not a kit for setting up copies. A small start takes minutes; the full history (most of a day from the Sejm) is fetched only on our server, or by whoever asks for it. |
| **The site is built only on our server** | It is the only place the data will be. |
| **Proposed changes are checked on a small sample on GitHub, and with the full data on our server**, and the full checks run again before every upload | GitHub's checks become fast (seconds instead of minutes); the server's check finds a mistake that only the real data shows before the change is merged. |
| **The site keeps publishing its data for others** (`api.html`, and the files the pages load) | The pages need these files to work, and the open API is one of the site's features. It only offers what the pages already show, not the full texts. |
| **The data already on GitHub stays in its history** | Removing it would mean rewriting the project's whole history, which breaks every copy and open change. The aim is to stop offering the data from now on; what was public stays public either way. |
| **Posting to X moves to our server** when the rest does | X's login is stored on GitHub today in encrypted form; on the server it is not public at all. |
| **Backups: every night to the website's Hostinger account**, outside its public folder, keeping a week of daily copies and one a month for a year | A backup of the site's data is part of the website, so it may be kept there, within the account's storage limit (about 3 GB at most); the server already has the login it uses to upload the site, so nothing new is needed. It is a second place apart from our server. Some of the data takes hours to download again, and some (text read from scanned documents) is slow to recreate. A backup is restored and built from once a week, automatically; a failure is reported on Discord. |
| **League accounts and Kompas answers move into Hostinger's MySQL database first** | They are the only private data the site holds (sign-ins, email addresses, Kompas answers), and a database suits them better than the files they are kept in now. This step is independent of the rest. |

## What we need from you

1. **A decision: do you agree to move the Sejm's data off GitHub as described?**
2. **If yes, one thing only you can set up**, before the database work starts (we will walk you through it):
   **a GitHub token** on your account, limited to one permission ("commit statuses") on this repository, so our
   server can mark each proposed change as passed or failed with the real data. You send it to us privately, never
   in a chat or on GitHub.

Everything else above we carry out, in steps that each leave the site working (Part B, section 9), finishing before
the earlier terms are added so they never go onto GitHub.

# Part B: technical detail

## 1. What is true today

Checked on 16 December 2026.

### 1.1 What `data/` holds

| Kind | Files | Size | Made by |
|---|---|---|---|
| Fetched from the Sejm | `prints/` (texts of 3,489 prints, with OCR), `acts/` (acts in force, ELI), `speeches/` (215 days of transcripts), `passed/`, `votings/`, `questions.json`, `committee_sittings.json`, `committees.json`, `vetoes.json` (OCR), `processes.json`, `proceedings.json`, `mps.json`, `clubs.json`, `past_terms.json`, `rcl.json`, `consultations.json` | ~965 MB | `python -m sejmomat fetch` |
| Read once from other sources, by hand or by a local tool | `schools.json` (the Sejm's MP pages, in a browser), `survey.json` (consultation PDFs saved by hand), `election_2023.json` (PKW), `geo/` (GUGiK), `districts.json` (Wikipedia), `seating.json` (the Chancellery's plan) | ~1 MB | `sejmomat.schools`, `sejmomat.survey`, `tools/pkw.py`, `tools/geo.py`, `tools/districts.py`, `tools/seating.py` |
| Written by us | `ai/` (AI summaries, Kompas explanations, blocked prints), `kompas.json`, `kompas_sittings/`, `parties.json`, `gov_parties.json`, `cannot_vote.json`, `interests.json`, `tags.json`, `posts_order.json` | ~0.8 MB | by hand, Claude subagents, the Discord bot |
| Workflow state | `social.json` (what was posted), `x_token.enc` (X's login, encrypted) | 8 KB | the social workflows |

Some of the fetched data is slow or impossible to fetch again: the first full committee check took 5.5 hours, the
transcripts of the whole term are a large download, OCR of scanned prints and vetoes runs once per document, and
`schools.json` and `survey.json` were collected by hand. Whatever replaces git must be backed up.

### 1.2 What the site publishes anyway

The built site publishes 130 MB in `api/v1/` (every vote with every MP's ballot, MPs, bills, prints' metadata) and
271 MB in `dane/` (every speech, 140 MB; debates, 104 MB; ballots by sitting; questions). The browser scripts load
these files, and `api.html` offers the API to others. Moving the data out of git does not stop anyone collecting
these; it stops the repository being a second, more complete copy. What is only in the repository today is the
texts: prints (524 MB), acts (260 MB) and passed laws (23 MB). The site keeps publishing `api/v1/` and `dane/`
(Part A).

### 1.3 Who reads `data/`

- **The build:** `update.yml` on GitHub (fetch, commit to `main`, build, check, upload) and `tools/vps/site.sh` on the
  VPS (the same, every 10 minutes, with its own checkout). 92 of the 630 commits on `main` are data updates.
- **Tests:** `test_votes.py` (the browser's vote rule against every vote of the term), `test_election.py`,
  `test_geo.py`, `test_live_ai.py`; and `tests.yml`'s site job, which builds the whole site from `data/`.
- **The stream** (`tools/livestream.py`, `tools/live_ai.py`) on the VPS reads prints, the agenda, speeches, MPs, the
  seating plan and the AI summaries from its checkout, pulled every 10 minutes.
- **The Discord bot** commits `data/ai/bills.json` and `data/kompas_sittings/` and pushes them.
- **The social workflows** read and commit `social.json` and `x_token.enc` in sparse checkouts.
- **Local tools:** `sejmomat.posts`, `tools/clips.py`, `tools/kompas_sitting.py` (which reads the published site).

### 1.4 Readers' data

League accounts, email addresses, Kompas answers kept on accounts, speedrun results and the hashed addresses of AI
requests are not in the repository: the PHP scripts keep them in JSON files with file locks on Hostinger, outside the
web root. They are the most private data the site holds.

### 1.5 The history

Everything committed so far stays in git's history, in every clone and every fork, whatever happens to `data/` now.
Removing it means rewriting `main`'s history and force-pushing it: every clone and open branch must be made again,
and GitHub keeps old commits reachable through pull request refs until its support purges them; forks keep theirs.
So the history stays (Part A): the aim is to stop offering the data from now on, and what was public stays public
either way.

## 2. The database

**SQLite on the VPS**, in WAL mode, rather than a database server:

- one writer (the fetch in `site.sh`) and a few readers (the build, the stream, local tools on the VPS), which WAL
  handles without blocking;
- no server to run, secure or upgrade beside the stream; a backup is a file (`sqlite3 .backup`);
- a copy of the file is the live site's exact data, to look into a problem readers saw.

PostgreSQL would be the choice if something on another machine had to query it live, or if several processes wrote
at once. Neither is planned; moving from SQLite to PostgreSQL later is a contained change behind the data layer (3).

**Contents.** One table per kind of record (sittings, votes, ballots, MPs, clubs and memberships, prints and their
text, processes, acts, speeches, committees and meetings, questions, vetoes), with the term in every key, as
`docs/kadencje.md` requires. Long texts (prints, acts, transcripts) as text columns. The structure lives in the
repository (`sejmomat/schema.sql` and numbered migrations).

**Fetching by period.** The repository is the source of sejmomat.pl, not a kit for setting up copies of it, so a
fresh checkout does not fetch the whole history. `python -m sejmomat fetch` takes options (`sejmomat/period.py`,
December 2026; all but `--term`):

- `python -m sejmomat fetch`: what is due, as now. With `SEJMOMAT_DB` naming a database that does not exist: a new
  one with the current term's MPs and clubs and its last 2 sittings, with all that belongs to them (minutes, not
  hours). It is marked partial: later plain fetches go on from its first day, and no site is built from it.
- `--sittings 68-71`, `--since 2026-11-01`, `--until …`: a period, with what belongs to it (votes, prints voted on,
  transcripts of its days, committee meetings in it, questions asked in it).
- `--only votes,prints,speeches,committees,questions,acts,vetoes`: some kinds only.
- `--term 9`: another term, the same way; the import of the earlier terms is this command.

What is stored says what was covered, so a later run fills the gaps without fetching anything twice (no separate log
of runs is kept), and the whole history is fetched only on the server (and by anyone who asks for it). A period leaves
what is outside it as stored, and also fetches again what was stored without its original record (7).

**What it adds over the JSON files.**

- **Foreign keys** (`PRAGMA foreign_keys = ON`): ballots reference MPs, votes sittings, speeches MPs and prints, club
  memberships MPs and clubs. A fetch that would break a link fails inside its transaction. `check_data.py` stays for
  what keys cannot express (seat totals, comparison with the published site).
- **A person table** across terms, referenced by each term's MP rows: the match by name and birth date
  (`data/past_terms.json` today) is made once, stored, and joined on.
- **One transaction per fetch step:** a failed or interrupted fetch rolls back; with files, each is written on its own.
- **WAL snapshots:** the stream and the build read a consistent state while the fetch writes.
- **Indexes** for the lookups the stream, the bot and per-page queries need (ballots by MP, speeches by MP, by print
  and by day, votes by print). Measured today: one MP's speeches take 0.28 s, scanning all 215 transcript files.
  With the data layer (3), pages load only what they need, which keeps memory in hand once several terms are loaded.
- **FTS5** over speeches and print texts, on the dictionary forms `speeches.lemmas()` already produces (Morfeusz 2),
  so a search matches every form of a word. *Done 21 December 2026* (`sejmomat/search.py`, `python -m sejmomat szukaj`):
  every reading of each word indexed, the texts not copied (contentless tables); +153 MB, the import 63 s instead of
  20, a search 0.2 s.
- **Ad hoc SQL** for questions about the data (the `sejmomat-qa` agent, DB Browser for SQLite).
- **One file** to copy, back up and restore, instead of 10,600.
- **`schema.sql`** documents every record and relation in one place.

**Backups.** A nightly copy (`sqlite3 .backup`, then zstd: about 150 MB today) to the hosting account, in
`domains/sejmomat.pl/backup/` (outside `public_html`, never served), with `rsync` over the SSH login the VPS already
uploads the site with; the last 7 days and the first of each month for 12 months, pruned by the same script. About
3 GB at most, within the account's storage limit (checked before stage 3, 9; the script refuses to upload when the
account's free space would fall under 2 GB). The upload's `--delete` covers only `public_html`, so it never touches
them. A weekly check restores the
latest copy and builds from it (7).

## 3. The data layer

Today every module opens its JSON file itself (`model.py`, `committees.py`, `speeches.py`, …). A data layer
(`sejmomat/store.py`) comes first, with functions returning what the modules use now. At first it reads the JSON
files, so nothing changes and the move can be checked: the site built before and after compared file by file
(`diff -rq`). Then the same functions read the database, checked the same way. With the layer in place, a page can
ask for only what it needs, which is what keeps memory in hand once several terms are loaded (`docs/kadencje.md`).

## 4. Build, tests and pull requests

- **The build** runs in `site.sh` on the VPS, as now: fetch into the database, build, check, upload. Its checks
  before upload grow to all of what `tests.yml`'s site job runs today: `check_site.py`, `check_data.py --against`
  the published site, `check_pages.js`, and the vote-rule check of `test_votes.py` over every vote. A failed check
  stops the upload and the site keeps the last good build (`site.sh` already does this for the data check).
- **A sample dataset** under `tests/sample/`: a few sittings, their votes and ballots, the MPs and clubs in them, a
  few prints with their bills, speeches and committee meetings, made from the database by a script
  (`tools/sample_data.py`) and committed. It is public data, small enough not to matter (a few MB).
- **Tests** that read `data/` use the sample instead.
- **Pull requests:** `tests.yml`'s site job builds the site from the sample and runs the same checks on it (seconds).
  The VPS also checks each open pull request with the real data (7): before the merge, not after.
- **Reproducing a build:** today a commit holds both code and data. Afterwards a build is the code's commit plus the
  database at a moment; `site.sh` logs both (the commit and the time of the database's last change), and the
  history tables (7) give the data as it was at any moment.

## 5. The rest

- **The stream** reads the database on the same machine instead of its checkout's `data/`; the 10-minute pull stays
  for code and the files we write.
- **The Discord bot** keeps committing AI summaries and Kompas sets: they are ours and stay in git.
- **The social posting** (`social.yml`, `social-adoz.yml`, `social-video.yml`) moves to the VPS at the switch, as
  systemd timers; `social.json` and X's token become files there, and `x_token.enc` leaves the repository.
- **`update.yml`** is retired at the switch; the quick publish (`assets.yml`) is unchanged.
- **The VPS becomes the one machine the site's updates depend on.** If it is down, the site stays up (Hostinger
  serves the last build) but is not updated. The stream already depends on it, and `site.sh` already runs at idle
  priority so the stream comes first.
- **Readers' data:** `fantasy.php`, `speedrun.php` and `ai-request.php` move from JSON files to the hosting's MySQL,
  with tables created by the scripts and `tests/test_server.py` run against a local MySQL or SQLite. Independent of
  the rest, and the most private data, so done first.

## 6. Many terms (`docs/kadencje.md`)

- **Keys carry the term:** `(term, sitting)`, `(term, sitting, vote)`, `(term, mp_id)`, `(term, print)`. The terms
  plan's `data/kadencja/<n>/` layout (its section 6, "Data", and much of its stage 4) is not needed: no files move, a
  query filters by term.
- **People:** a `person` table (slug, name, birth date) and each term's `mp` row referencing it. The register
  (`data/people.json` in the terms plan) stays in git as the source, since slugs are given by hand and must never
  change; the fetch adds new MPs to the database, and a new person's slug is written to the register for review.
  A unique slug is enforced by the database; matching across terms (name, birth date, the hand-kept exceptions)
  stays in code and is stored once, not redone each build.
- **Lasting pages** (people, constituencies, topics) are built from joins across terms, with only their rows in
  memory: the memory risk of four terms in one process goes away for them, and per-term pages load one term.
- **Hand-kept data keyed by the 10th term's numbers** (`tags.json`, `kompas.json`, `cannot_vote.json`,
  `parties.json`, `seating.json`, `ai/`) stays in git, gains the term as the terms plan says, and is loaded into
  tables with foreign keys at the start of a build: a tag or Kompas question pointing at a missing vote fails the
  build instead of vanishing from a page.
- **`api/v2`** (per term, and `osoby/<slug>.json`) is written from queries.
- **Club lineage**, if it comes (terms plan, section 12), is a table of links between terms' clubs.
- **Import of the 9th, 8th and 7th terms** goes into the database; the repository never holds them.

## 7. Safeguards, and what remains

- **History tables.** Each fetched table has a `<table>_history` twin; an update that changes or deletes a row first
  copies the old row there with `valid_until`. A record as of any date is a query, nothing an update does is lost,
  and `site.sh` writes a daily report of the changes (rows added, changed, deleted per table, with ids, and the
  fields that changed), posted by the Discord bot. The Sejm's data changes little once published, so the history
  stays small.
- **Backups** (2): nightly to the hosting account outside `public_html`, 7 daily and 12 monthly kept. A weekly job (`tools/vps/restore-test.sh`,
  systemd timer, idle priority) restores the latest copy into a scratch folder, runs `PRAGMA integrity_check`,
  builds the site from it and compares the build with the live one (`check_data.py --against`); any failure is
  posted to Discord by the bot.
- **Emergency update** (`.github/workflows/emergency.yml`, run by hand): downloads the latest backup from the hosting
  account with the SSH secrets `update.yml` already uploads with, runs `fetch`, builds, checks (`check_data.py --against` and the rest)
  and uploads, as `update.yml` does now. The database is not written back and is deleted with the runner; on its
  return the VPS's `fetch` covers everything since its own last run (each run records what it covered, 2), so the
  gap fills itself. Tested once at the switch (stage 5).
- **Real-data checks of pull requests** (`tools/vps/pr-check.sh`, every 10 minutes, idle priority, never while the
  stream is on air, and under `site.sh`'s lock: a full build peaks at about 3.5 GB of the VPS's 7.7 GB, so the check
  and the site's own build never run at once, the site's coming first): for each open pull request's new head
  commit, the merge with `main` is built from the database in a scratch checkout, `check_site.py`, `check_data.py
  --against` and `check_pages.js` run, and the result is posted as a commit status ("site (real data)") with a
  fine-grained token limited to commit statuses (made by the owner, kept in `/etc/sejmomat-site.env`). Only pull
  requests by the repository's collaborators are built (building runs the pull request's code on the VPS); others
  need a collaborator's label (`sprawdź`) first.
- **Unknown fields:** every fetched record is also kept as the API gave it, in a table of its own (`raw`: kind, key,
  compressed JSON; a column in each table would be lost whenever a list is replaced). `fetch` notes every field seen
  (`raw_field`) and names the new ones at the end of its output, for the daily report. A migration can then fill a new
  column from the stored JSON. Not kept: the HTML pages of the speeches and the PDFs. Records stored before December
  2026 came from the files, which do not have the originals: the lists fetched whole (MPs, clubs, committees, their
  meetings, questions, prints, bills) fill in at the next fetch; old votes, processes and speeches when
  `fetch --sittings` asks for them.
- **One writer:** only `fetch` writes fetched data, and it runs under `site.sh`'s lock (`flock`); the bot and the
  hand-kept data write to git, not to the database.

What remains:

- **Migration effort:** every module reading `data/` moves behind the data layer (3), each step checked by an
  identical build; the largest change to the code since the build refactors.
- **Real-data checks wait for the stream:** on sitting days a pull request's real-data status can take hours.
- **SQL** only in the data layer (`sejmomat/store.py`) and the migrations; adding a new kind of data touches them.

## 8. Moving the data over

- **Import from the files, never from the API.** `tools/import_json.py` reads `data/` into an empty database in one
  transaction; rerunnable from scratch (it drops and recreates). What the API no longer serves (the timetables kept
  since sitting 68, the OCR text of scanned prints and vetoes, transcripts and committee checks that took hours) only
  exists in the files.
- **Three checks before it counts as done:**
  1. counts per kind (votes, ballots, MPs, prints, speeches, meetings, questions, acts…) in the files and the tables;
  2. a round trip: an export writes the database back in the JSON files' shapes and is compared with `data/`
     structure for structure (every key, value and order where order matters), which catches dropped fields, text
     encoding, number types, dates and time zones; the raw JSON column (7) keeps anything the schema does not model;
  3. the whole site built from the database and from the files, compared file by file (`diff -rq`).
- **A database must say it is complete.** A `meta` table records the import (commit, date, counts). `site.sh` refuses
  to build from a database without it, so an empty one (which `fetch` would fill with only the last 2 sittings: 2)
  never reaches the upload. Behind that, `check_data.py --against` already refuses a build that loses a published
  sitting, MP or bill.
- **A parallel run before the switch.** After the import, `site.sh` fetches into the database while `update.yml` keeps
  committing the files. A daily job exports the database and compares it with the latest files; a difference is
  logged and investigated. The switch waits until they have matched through at least two sitting weeks. Only one
  side's build is uploaded meanwhile (GitHub's, as now).
- **Rollback.** The data layer (3) reads the files or the database by one setting; until the files leave the
  repository, going back is that setting plus re-enabling `update.yml`.
- **Removal last.** The fetched files are removed (stage 5) only after the switch has run cleanly for a while and a
  backup has been restored and built from. The last commit with them is tagged (`dane-json`), so the import can be
  repeated from it at any time.
- **Not at the same time as the terms plan's conversions** (its stage 4): one migration at a time, so a difference
  in the comparisons has one cause.
- **On a day with no sitting:** the import, the switch and the stream's move to the database.

## 9. Stages

**Before stage 3**, four things are checked or set up on the servers:

- **Free disk on the VPS** (`df -h /`): the files and the database side by side during the parallel run need about
  2 GB more, and the backups' scratch copies another 1 GB.
- **PHP's MySQL driver on the hosting** (`pdo_mysql`, standard at Hostinger, PHP 8.3 there): a one-line page that
  reports it, removed afterwards. Needed by stage 1, so checked before it.
- **Room on the hosting account:** its plan's disk and file-count limits in hPanel against what the site already
  uses, leaving at least 5 GB for the backups (3 GB) and headroom; and that `domains/sejmomat.pl/backup/` is
  outside what the web serves.
- **A GitHub token** limited to commit statuses on this repository, made by the owner, for the real-data checks.

Each stage leaves the site working and is checked before the next.

1. **Readers' data to MySQL** (5). Independent; checked by `tests/test_server.py`.
2. **The data layer** reading the JSON files (3). Checked by building before and after: no file differs.
3. **The database:** schema, the import from `data/` and its three checks (8), `fetch` writing into it (with
   periods and the limited first fetch), the parallel run against `update.yml`'s files, the data layer reading it.
   The stream switched to it on a day with no sitting.
   *First part done 18 December 2026:* the schema, the import with its three checks passed on the real data, the export,
   the data layer reading it (`SEJMOMAT_DB`). *Second part:* `fetch` writing into it through the same layer.
   *Parallel run:* `tools/vps/baza.sh` on the stream's VPS, a job of its own (`site.sh` would also commit and upload).
   *Third part:* fetching by period, the limited first fetch, the API's raw records kept (7).
   Left: `--term` (with the terms plan: the data's lists and the code assume one term), the full-text index, the person
   table (with the terms plan). *The stream* reads through the data layer (21 December 2026); it is pointed at the
   database at the switch, as the VPS's parallel database is not fetched while the stream is on air.
4. **Sample dataset and tests** (4): tests and the pull requests' site job on the sample, the full checks in
   `site.sh`, the real-data checks of pull requests on the VPS (7).
   *First part done 23 December 2026:* `tests/sample/` (sittings 71 and 72, the Kompas's votes; 7 MB), the tests on
   it, the test job building the site from it with the link and data checks (`SEJMOMAT_DATA`). *Second part:* the
   full checks in `site.sh`, the real-data checks of pull requests on the VPS; then the site job builds the sample only.
   *Second part, 23 December 2026:* `tools/vps/checks.sh` (all of the site job's checks and the vote rule on every
   vote) run by `site.sh` and by `tools/vps/pr-check.sh`, which posts "site (real data)". Two changes to section 7's
   plan: until the switch it builds from the files on main, not the database (fetched here only after the stream, it
   trails the published site, and the comparison with it would fail); and pull requests from outside are not built at
   all rather than on a collaborator's label (a label does not say which commit was looked at).
5. **The switch**, once the parallel run has matched for two sitting weeks: `update.yml` retired, the social posting
   on the VPS, the history tables, daily report, backups and their weekly restore test running, the emergency update
   tried once; later, the fetched files removed from `data/` and added to `.gitignore`, the last commit with them
   tagged `dane-json`.
   *History, 23 December 2026:* one table `history` rather than a twin per table: the fetch writes whole units (a
   list, a sitting, a day), so each unit is split into its entries before and after a write and only the entries that
   changed are kept (`sejmomat/history.py`, `database.keep_history`); an entry as of any moment is `store.as_of`, the
   changes of a period `python -m sejmomat zmiany`. The Sejm's own records keep only their latest version (`raw`).
   *Backups, 23 December 2026:* `tools/vps/backup.sh` and `restore-test.sh` as in 2 and 7; until the switch they copy
   the parallel run's database, and the weekly test does not compare its build with the published site (it trails it).
   The account's free space cannot be read from its shell, so the backups' own total is capped (`BACKUP_LIMIT_MB`).
6. **Earlier terms** (`docs/kadencje.md`, stage 5) imported straight into the database, never into git.

**Order with the terms plan.** Its stages 1 to 3 (person register, name addresses, the term in addresses) do not
depend on this and can go first. Stages 2 to 5 here come before its stage 4 (data and build by term), which then
becomes the term column and the data layer taking a term, rather than moving files; and before its stage 5, so the
7th to 9th terms are never committed.
