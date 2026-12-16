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
- **No new services, no new costs.** The database is a single file on the server we already have, and backups go to
  the Hostinger account we already have.
- **If the server is down, the site stays up** (Hostinger keeps showing the last version) but is not updated until
  the server is back. The live stream already depends on the same server in the same way.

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

## What we have decided, and why

| Decision | Why |
|---|---|
| The data goes into **SQLite**, a database kept as one file on the server | Nothing else needs to run or be maintained beside the stream; backing it up is copying a file. A bigger database system (PostgreSQL) is only worth it if several machines needed the data at once, and none do. |
| **Text we write ourselves stays on GitHub**: AI summaries, Kompas questions, party groupings, the seating plan and similar | It is small, and it is approved by reviewing changes on GitHub (the Discord bot's "Opublikuj" works this way). Moving it would lose that. |
| **Data collected once by hand stays on GitHub**: MPs' education, consultation results | It is small and cannot be downloaded again automatically, so GitHub is its safest copy. |
| **The site is built only on our server** | It is the only place the data will be. |
| **Proposed changes are checked on a small sample of the data**, and the full checks run on the server before every upload | The checks on GitHub become fast (seconds instead of minutes). A mistake that only shows with the real data is still stopped before readers see it, though it is found after a change is merged rather than before. |
| **The site keeps publishing its data for others** (`api.html`, and the files the pages load) | The pages need these files to work, and the open API is one of the site's features. It only offers what the pages already show, not the full texts. |
| **The data already on GitHub stays in its history** | Removing it would mean rewriting the project's whole history, which breaks every copy and open change. The aim is to stop offering the data from now on; what was public stays public either way. |
| **Posting to X moves to our server** when the rest does | X's login is stored on GitHub today in encrypted form; on the server it is not public at all. |
| **Backups: every night to the Hostinger account**, outside the public website, keeping a week of daily copies and one a month | Some of the data takes hours to download again, and some (text read from scanned documents) is slow to recreate. A backup is tested by restoring it once a week. |
| **League accounts and Kompas answers move into Hostinger's MySQL database first** | They are the only private data the site holds (sign-ins, email addresses, Kompas answers), and a database suits them better than the files they are kept in now. This step is independent of the rest. |

## What we need from you

One decision: **do you agree to move the Sejm's data off GitHub as described?** Everything else above we can carry
out, in steps that each leave the site working (Part B, section 6), finishing before the earlier terms are added so
they never go onto GitHub.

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
- the same file can be copied to a laptop to build or investigate locally.

PostgreSQL would be the choice if something on another machine had to query it live, or if several processes wrote
at once. Neither is planned; moving from SQLite to PostgreSQL later is a contained change behind the data layer (3).

**Contents.** One table per kind of record (sittings, votes, ballots, MPs, clubs and memberships, prints and their
text, processes, acts, speeches, committees and meetings, questions, vetoes), with the term in every key, as
`docs/kadencje.md` requires. Long texts (prints, acts, transcripts) as text columns. The structure lives in the
repository (`sejmomat/schema.sql` and numbered migrations), so the site can be set up on another server from
the repository and a fresh fetch.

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
  Reading every JSON file takes about 2.5 s of a two-minute build, so the build itself gets little faster; the gain
  is in targeted lookups and in memory once several terms are loaded (3).
- **FTS5** over speeches and print texts, on the dictionary forms `speeches.lemmas()` already produces (Morfeusz 2),
  so a search matches every form of a word.
- **Ad hoc SQL** for questions about the data (the `sejmomat-qa` agent, DB Browser for SQLite).
- **One file** to copy, back up and restore, instead of 10,600.
- **`schema.sql`** documents every record and relation in one place.

**Backups.** A nightly copy, compressed, to the Hostinger account outside the web root (as the league's data), over
the SSH login `site.sh` already uses; the last 7 days and one a month (fewer if the account's space is short,
checked before stage 3). A weekly check restores the latest copy and builds from it.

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
- **Pull requests:** `tests.yml`'s site job builds the site from the sample and runs the same checks on it. That is
  fast (seconds rather than minutes), but it sees only the pages the sample has; a change that breaks a page only
  the real data produces is caught on the VPS before upload, after the merge. That is the main trade-off: such a
  break no longer reaches readers, but it is found after the merge rather than before.
- **Reproducing a build:** today a commit holds both code and data. Afterwards a build is the code's commit plus the
  database at a moment; `site.sh` logs both (the commit and the database's last fetch), and the backups allow going
  back a week.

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

## 6. Stages

Each stage leaves the site working and is checked before the next.

1. **Readers' data to MySQL** (5). Independent; checked by `tests/test_server.py`.
2. **The data layer** reading the JSON files (3). Checked by building before and after: no file differs.
3. **The database:** schema, an import from `data/`, `site.sh` fetching into it, the data layer reading it. Checked
   the same way; the stream switched to it on a day with no sitting.
4. **Sample dataset and tests** (4): tests and the pull requests' site job on the sample, the full checks in
   `site.sh`.
5. **The switch:** `update.yml` retired, the social posting on the VPS, the fetched files removed from `data/` and
   added to `.gitignore`, backups running and restored once.
6. **Earlier terms** (`docs/kadencje.md`, stage 5) imported straight into the database, never into git.

Stages 2 to 5 should come before the earlier terms are imported, so the 7th to 9th terms are never committed.
