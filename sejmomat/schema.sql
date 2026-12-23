-- The Sejm's data (docs/dane.md, part B 2): everything `python -m sejmomat fetch` downloads, one table per kind of
-- record, the term in every key. Read and written only by sejmomat/database.py, behind sejmomat/store.py.
--
-- `pos` is a record's place in the Sejm's own list, where that order is not its key. Short lists that belong to one
-- record (a bill's documents, the print numbers an item cites) are JSON arrays in a text column: SQLite's json_each()
-- searches them. Print numbers in them may name prints we do not hold, so they are not foreign keys.
-- Foreign keys are checked at the end of a transaction: a list is replaced whole, then its references must hold.
-- A change to this file raises the version (PRAGMA user_version); until the switch a database of an older one is made
-- again from the files, after it a change is a numbered migration.

CREATE TABLE meta (                    -- the import (when, from which commit, counts) and the fetch's own notes
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) WITHOUT ROWID;

-- people ----------------------------------------------------------------------------------------------------------
CREATE TABLE club (
    term INTEGER NOT NULL,
    id TEXT NOT NULL,                  -- "KO"; a club that ended stays, for the ballots cast in it
    name TEXT,                         -- NULL: known only from ballots
    pos INTEGER,                       -- NULL: not on the Sejm's list now
    PRIMARY KEY (term, id)
) WITHOUT ROWID;

CREATE TABLE mp (
    term INTEGER NOT NULL,
    id INTEGER NOT NULL,
    pos INTEGER NOT NULL,
    name TEXT NOT NULL,                -- first name first
    last_name TEXT NOT NULL,
    club TEXT,
    active INTEGER NOT NULL,
    district_name TEXT,
    district INTEGER,
    voivodeship TEXT,
    birth_date TEXT,
    education TEXT,
    profession TEXT,
    votes_won INTEGER,                 -- in the election
    oath_date TEXT,
    mandate_end TEXT,
    inactive_cause TEXT,
    waiver TEXT,                       -- why the mandate ended, in the Sejm's words
    PRIMARY KEY (term, id),
    FOREIGN KEY (term, club) REFERENCES club DEFERRABLE INITIALLY DEFERRED
) WITHOUT ROWID;

CREATE TABLE past_term (               -- earlier terms asked for, one with an empty list included
    term INTEGER PRIMARY KEY,
    pos INTEGER NOT NULL
);

CREATE TABLE past_mp (                 -- their MPs, to count terms served
    term INTEGER NOT NULL REFERENCES past_term DEFERRABLE INITIALLY DEFERRED,
    pos INTEGER NOT NULL,
    name TEXT NOT NULL,
    birth_date TEXT NOT NULL,
    PRIMARY KEY (term, pos)
) WITHOUT ROWID;

-- committees ------------------------------------------------------------------------------------------------------
CREATE TABLE committee (
    term INTEGER NOT NULL,
    code TEXT NOT NULL,
    pos INTEGER NOT NULL,
    name TEXT,
    type TEXT,
    PRIMARY KEY (term, code)
) WITHOUT ROWID;

CREATE TABLE committee_member (
    term INTEGER NOT NULL,
    committee TEXT NOT NULL,
    mp INTEGER NOT NULL,
    pos INTEGER NOT NULL,
    function TEXT,                     -- chairs and deputies
    PRIMARY KEY (term, committee, mp),
    FOREIGN KEY (term, committee) REFERENCES committee DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY (term, mp) REFERENCES mp DEFERRABLE INITIALLY DEFERRED
) WITHOUT ROWID;

CREATE TABLE committee_list (          -- committees whose meetings were fetched, in the order fetched
    term INTEGER NOT NULL,
    committee TEXT NOT NULL,
    pos INTEGER NOT NULL,
    PRIMARY KEY (term, committee)
) WITHOUT ROWID;

CREATE TABLE committee_meeting (
    term INTEGER NOT NULL,
    committee TEXT NOT NULL,           -- may have been dissolved since, so not a foreign key to committee
    num INTEGER NOT NULL,
    pos INTEGER NOT NULL,
    date TEXT,
    start TEXT,
    finish TEXT,
    status TEXT,
    closed INTEGER,
    remote INTEGER,
    joint TEXT NOT NULL,               -- JSON: the other committees' codes
    agenda TEXT NOT NULL,              -- JSON: [[level, text], ...]
    prints TEXT NOT NULL,              -- JSON
    video TEXT,
    stream TEXT,
    transcript INTEGER,                -- NULL: not checked
    PRIMARY KEY (term, committee, num),
    FOREIGN KEY (term, committee) REFERENCES committee_list DEFERRABLE INITIALLY DEFERRED
);
CREATE INDEX committee_meeting_date ON committee_meeting (term, date);

-- sittings and votes ----------------------------------------------------------------------------------------------
CREATE TABLE sitting (                 -- a sitting with votes or transcripts
    term INTEGER NOT NULL,
    number INTEGER NOT NULL,
    votes_fetched INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (term, number)
) WITHOUT ROWID;

CREATE TABLE proceeding (              -- the Sejm's calendar: agendas, and timetables it later takes down
    term INTEGER NOT NULL,
    pos INTEGER NOT NULL,
    number INTEGER NOT NULL,           -- 0 until the Sejm numbers the sitting
    title TEXT,
    dates TEXT NOT NULL,               -- JSON
    current INTEGER,
    agenda TEXT,                       -- HTML
    schedule TEXT,                     -- HTML
    PRIMARY KEY (term, pos)
);

CREATE TABLE vote (
    term INTEGER NOT NULL,
    sitting INTEGER NOT NULL,
    number INTEGER NOT NULL,
    date TEXT,
    day INTEGER,                       -- of the sitting
    kind TEXT,
    title TEXT,
    topic TEXT,
    description TEXT,
    majority_type TEXT,
    majority_votes INTEGER,
    yes INTEGER,
    no INTEGER,
    abstain INTEGER,
    not_participating INTEGER,
    total_voted INTEGER,
    PRIMARY KEY (term, sitting, number),
    FOREIGN KEY (term, sitting) REFERENCES sitting DEFERRABLE INITIALLY DEFERRED
) WITHOUT ROWID;
CREATE INDEX vote_date ON vote (term, date);

CREATE TABLE ballot (
    term INTEGER NOT NULL,
    sitting INTEGER NOT NULL,
    vote INTEGER NOT NULL,
    pos INTEGER NOT NULL,              -- by club, then choice, then MP, in the Sejm's order
    mp INTEGER NOT NULL,
    club TEXT NOT NULL,                -- the MP's club at the time
    choice TEXT NOT NULL,              -- Y, N, A, X (sejmomat/votes.py)
    PRIMARY KEY (term, sitting, vote, pos),
    FOREIGN KEY (term, sitting, vote) REFERENCES vote DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY (term, mp) REFERENCES mp DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY (term, club) REFERENCES club DEFERRABLE INITIALLY DEFERRED
) WITHOUT ROWID;
CREATE UNIQUE INDEX ballot_mp ON ballot (term, mp, sitting, vote);

-- transcripts -----------------------------------------------------------------------------------------------------
CREATE TABLE speech_day (
    term INTEGER NOT NULL,
    date TEXT NOT NULL,
    sitting INTEGER NOT NULL,
    day INTEGER,                       -- of the sitting
    videos TEXT NOT NULL,              -- JSON
    PRIMARY KEY (term, date, sitting),   -- a date can belong to two sittings
    FOREIGN KEY (term, sitting) REFERENCES sitting DEFERRABLE INITIALLY DEFERRED
) WITHOUT ROWID;

CREATE TABLE speech (
    term INTEGER NOT NULL,
    date TEXT NOT NULL,
    sitting INTEGER NOT NULL,
    num INTEGER NOT NULL,
    mp INTEGER,                        -- NULL: not an MP (a minister, the President)
    name TEXT,
    function TEXT,
    start TEXT,
    finish TEXT,
    unspoken INTEGER,
    rapporteur INTEGER,
    point TEXT,
    agenda TEXT NOT NULL,              -- JSON
    prints TEXT NOT NULL,              -- JSON
    text TEXT NOT NULL,
    PRIMARY KEY (term, date, sitting, num),
    FOREIGN KEY (term, date, sitting) REFERENCES speech_day DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY (term, mp) REFERENCES mp DEFERRABLE INITIALLY DEFERRED
);
CREATE INDEX speech_mp ON speech (term, mp);

-- prints, bills, acts ---------------------------------------------------------------------------------------------
CREATE TABLE print (
    term INTEGER NOT NULL,
    number TEXT NOT NULL,              -- "3278-A"
    title TEXT,
    date TEXT,
    process TEXT NOT NULL,             -- JSON: the first prints of its processes
    attachments TEXT NOT NULL,         -- JSON
    changed TEXT,                      -- the Sejm's changeDate; none for prints stored before December 2026
    PRIMARY KEY (term, number)
) WITHOUT ROWID;

CREATE TABLE print_text (              -- apart, so that lists of prints do not read the texts
    term INTEGER NOT NULL,
    number TEXT NOT NULL,
    text TEXT NOT NULL,
    size INTEGER NOT NULL,             -- bytes, UTF-8
    PRIMARY KEY (term, number),
    FOREIGN KEY (term, number) REFERENCES print DEFERRABLE INITIALLY DEFERRED
);

CREATE TABLE print_docx (              -- a Senate resolution's paragraphs
    term INTEGER NOT NULL,
    number TEXT NOT NULL,
    paragraphs TEXT NOT NULL,          -- JSON: [{"level", "text"}, ...]
    PRIMARY KEY (term, number),
    FOREIGN KEY (term, number) REFERENCES print DEFERRABLE INITIALLY DEFERRED
);

CREATE TABLE print_missing (           -- numbers tried that the Sejm does not have
    term INTEGER NOT NULL,
    number TEXT NOT NULL,
    PRIMARY KEY (term, number)
) WITHOUT ROWID;

CREATE TABLE process (
    term INTEGER NOT NULL,
    number TEXT NOT NULL,
    pos INTEGER NOT NULL,
    title TEXT,
    type TEXT,
    submitted TEXT,
    changed TEXT,
    closed TEXT,
    passed INTEGER,
    urgency TEXT,
    description TEXT,
    prints TEXT NOT NULL,              -- JSON
    PRIMARY KEY (term, number)
) WITHOUT ROWID;

CREATE TABLE process_stage (
    term INTEGER NOT NULL,
    process TEXT NOT NULL,
    pos INTEGER NOT NULL,
    date TEXT,
    name TEXT,
    decision TEXT,
    committee TEXT,
    depth INTEGER,
    PRIMARY KEY (term, process, pos),
    FOREIGN KEY (term, process) REFERENCES process DEFERRABLE INITIALLY DEFERRED
) WITHOUT ROWID;

CREATE TABLE rcl (                     -- government bills at the Government Legislation Centre
    term INTEGER NOT NULL,
    process TEXT NOT NULL,
    pos INTEGER NOT NULL,
    num TEXT,                          -- NULL: asked, has none
    link TEXT,
    PRIMARY KEY (term, process)
) WITHOUT ROWID;

CREATE TABLE consultation (
    term INTEGER NOT NULL,
    print TEXT NOT NULL,
    pos INTEGER NOT NULL,
    number TEXT,
    start TEXT,
    finish TEXT,
    results INTEGER,
    PRIMARY KEY (term, print)
) WITHOUT ROWID;

CREATE TABLE veto (
    term INTEGER NOT NULL,
    number TEXT NOT NULL,              -- the motion's print
    pos INTEGER NOT NULL,
    title TEXT,
    date TEXT,
    process TEXT,
    law_date TEXT,
    law TEXT,
    pages INTEGER,
    paragraphs TEXT NOT NULL,          -- JSON, read from the scan
    PRIMARY KEY (term, number)
);

CREATE TABLE passed_act (              -- the act as the Sejm passed it, which the Senate amends
    term INTEGER NOT NULL,
    process TEXT NOT NULL,
    url TEXT,
    text TEXT NOT NULL,
    PRIMARY KEY (term, process)
);

CREATE TABLE act (                     -- acts in force (ELI); not of any term
    eli TEXT PRIMARY KEY,              -- "DU/2026/524"
    has_record INTEGER NOT NULL,       -- 0: only the text is held
    title TEXT,
    type TEXT,
    status TEXT,
    announced TEXT,
    refs TEXT,                         -- JSON: the acts it changes, repeals, ...
    text TEXT NOT NULL,
    version TEXT NOT NULL              -- a hash of the record and the text
);

-- interpellations and written questions ---------------------------------------------------------------------------
CREATE TABLE question (
    term INTEGER NOT NULL,
    kind TEXT NOT NULL,                -- "interpellations", "writtenQuestions"
    num INTEGER NOT NULL,
    pos INTEGER NOT NULL,
    title TEXT,
    recipients TEXT NOT NULL,          -- JSON
    received TEXT,
    sent TEXT,
    late TEXT NOT NULL,                -- JSON: {recipient: days}
    web TEXT,
    PRIMARY KEY (term, kind, num)
) WITHOUT ROWID;

CREATE TABLE question_author (
    term INTEGER NOT NULL,
    kind TEXT NOT NULL,
    num INTEGER NOT NULL,
    pos INTEGER NOT NULL,
    mp INTEGER NOT NULL,
    PRIMARY KEY (term, kind, num, pos),
    FOREIGN KEY (term, kind, num) REFERENCES question DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY (term, mp) REFERENCES mp DEFERRABLE INITIALLY DEFERRED
) WITHOUT ROWID;
CREATE INDEX question_author_mp ON question_author (term, mp);

CREATE TABLE question_reply (
    term INTEGER NOT NULL,
    kind TEXT NOT NULL,
    num INTEGER NOT NULL,
    pos INTEGER NOT NULL,
    date TEXT,
    author TEXT,
    prolongation INTEGER,
    PRIMARY KEY (term, kind, num, pos),
    FOREIGN KEY (term, kind, num) REFERENCES question DEFERRABLE INITIALLY DEFERRED
) WITHOUT ROWID;

-- the Sejm's own records --------------------------------------------------------------------------------------------
-- As the API gave them, whole: what the tables above leave out can still be read from here, without asking again.
CREATE TABLE raw (
    term INTEGER NOT NULL,             -- 0 for acts in force, which are of no term
    kind TEXT NOT NULL,                -- "vote", "print", "process", ...
    key TEXT NOT NULL,                 -- "72/130", "3278-A"
    changed TEXT NOT NULL,             -- when the fetch last got it different (UTC)
    body BLOB NOT NULL,                -- JSON, zlib
    PRIMARY KEY (term, kind, key)
);

CREATE TABLE raw_field (               -- every field seen in them: a new one is reported by the fetch
    kind TEXT NOT NULL,
    field TEXT NOT NULL,               -- "votes[].club"
    seen TEXT NOT NULL,                -- first (UTC)
    PRIMARY KEY (kind, field)
) WITHOUT ROWID;

-- what the fetch changed (docs/dane.md, B 7) -----------------------------------------------------------------------------
-- Every write of the fetch replaces a unit (a list, a sitting's votes, a transcript day, a print, an act); each entry of
-- it (an MP, a vote, a question, a statement; "" for a unit kept whole) that it changes or removes is kept here as it
-- was, and one it adds is noted with no body. An entry as of any moment: the earliest row after it, else what the tables
-- hold now. The import from the files writes none.
CREATE TABLE history (
    kind TEXT NOT NULL,                -- "mps", "questions", "votings", "speeches", "print", "print_text", "act", ...
    key TEXT NOT NULL,                 -- which unit: a sitting, "2026-12-18/72", a print's number; "" for a list
    entry TEXT NOT NULL,               -- inside it: "130", "interpellations/12345", "statements/17"; "" for all of it
    until TEXT NOT NULL,               -- when this version stopped being the current one (UTC)
    body BLOB,                         -- that version (JSON or text, zlib); NULL: there was none, it was added then
    PRIMARY KEY (kind, key, entry, until)
) WITHOUT ROWID;
CREATE INDEX history_until ON history (until);

-- full-text search (sejmomat/search.py): each word's dictionary forms, rowid = the speech's or the print text's; the
-- texts themselves stay in their tables ("contentless"), and the writes in database.py keep these in step
CREATE VIRTUAL TABLE speech_search USING fts5(words, content='', contentless_delete=1, tokenize='unicode61 remove_diacritics 2');
CREATE VIRTUAL TABLE print_search USING fts5(words, content='', contentless_delete=1, tokenize='unicode61 remove_diacritics 2');

PRAGMA user_version = 5;
