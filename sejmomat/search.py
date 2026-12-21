"""Full-text search over the speeches and the prints' texts, in the database (docs/dane.md, part B 3: FTS5).

Every word is indexed by its dictionary forms (Morfeusz 2, the SGJP dictionary, as the word clouds use), so a search
for "szpital" finds "szpitali" and "szpitalach"; a form with several readings ("rolnicy": rolnik, rolnica) is indexed
under each. A word the dictionary does not know (a surname, a number) is indexed as written. The index holds only
these words (an FTS5 "contentless" table, rowid = the speech's or the print text's), and the texts stay where they are:
snippets are cut from them here.

`python -m sejmomat szukaj szpital` (SEJMOMAT_DB set): `--druki` for the prints, `--posel ID`, `--od`, `--do`,
`--kto` for who spoke most. Words must all appear; a word ending in * matches what begins so, as written.
"""
import argparse
import re
import sys
from collections import Counter
from functools import lru_cache

WORD = re.compile(r"\w+", re.U)


@lru_cache(maxsize=None)
def _analyser():
    try:
        import morfeusz2
    except ImportError:   # every word as written, both indexed and asked: still consistent
        return None
    return morfeusz2.Morfeusz(generate=False)


@lru_cache(maxsize=1_000_000)
def forms(word):
    """The dictionary forms of a word, lower case, or the word itself when the dictionary does not know it."""
    word = word.lower()
    m = _analyser()
    got = {a[2][1].split(":")[0].lower() for a in m.analyse(word) if a[2][2] != "ign"} if m else set()
    return tuple(sorted(got)) or (word,)


def words(text):
    """What the index holds for a text: each word's dictionary forms, in the text's order."""
    return " ".join(f for w in WORD.findall(text or "") for f in forms(w))


def match(query):
    """An FTS5 query for what a reader typed: every word, in any of its dictionary forms; "word*" as a prefix."""
    parts = []
    for raw in query.split():
        prefix = raw.endswith("*")
        for w in WORD.findall(raw):
            if prefix:
                parts.append(f'"{w.lower()}"*')
            else:
                parts.append("(" + " OR ".join(f'"{f}"' for f in forms(w)) + ")")
    if not parts:
        raise ValueError("nothing to search for")
    return " AND ".join(parts)


def snippet(text, query, around=12):
    """The text around the first word that matches, "…" where it is cut, the word in «»; or its beginning."""
    wanted, prefixes = set(), []
    for raw in query.split():
        for w in WORD.findall(raw):
            (prefixes.append(w.lower()) if raw.endswith("*") else wanted.update(forms(w)))
    tokens = list(WORD.finditer(text))
    hit = next((i for i, t in enumerate(tokens)
                if set(forms(t[0])) & wanted or any(t[0].lower().startswith(p) for p in prefixes)), None)
    if hit is None:
        return " ".join(text.split()[:2 * around]) + "…"
    a, b = tokens[max(0, hit - around)].start(), tokens[min(len(tokens) - 1, hit + around)].end()
    t = tokens[hit]
    out = f"{text[a:t.start()]}«{t[0]}»{text[t.end():b]}"
    return ("…" if a else "") + " ".join(out.split()) + ("…" if b < len(text) else "")


def main(argv):
    from . import store
    ap = argparse.ArgumentParser(prog="python -m sejmomat szukaj", description="Search the speeches (or prints) in the database.")
    ap.add_argument("words", nargs="+")
    ap.add_argument("--druki", action="store_true", help="the prints' texts, not the speeches")
    ap.add_argument("--posel", type=int, metavar="ID", help="one MP's speeches")
    ap.add_argument("--od", metavar="YYYY-MM-DD")
    ap.add_argument("--do", metavar="YYYY-MM-DD")
    ap.add_argument("--kto", action="store_true", help="who spoke so most often")
    ap.add_argument("--ile", type=int, default=20, help="results shown (20)")
    args = ap.parse_args(argv)
    query = " ".join(args.words)
    try:
        filters = {"since": args.od, "until": args.do, **({} if args.druki else {"mp": args.posel})}
        found = store.search(query, prints=args.druki, limit=None if args.kto else args.ile, **filters)
    except (ValueError, RuntimeError) as e:
        ap.error(str(e))
    if args.kto and not args.druki:
        who = Counter(r["name"] for r in found)
        print(f"{len(found)} wystąpień, {len(who)} osób")
        for name, n in who.most_common(args.ile):
            print(f"{n:6}  {name}")
        return
    print(f"{store.search_count(query, prints=args.druki, **filters)} "
          + ("druków" if args.druki else "wystąpień"))
    for r in found:
        head = f"druk nr {r['number']}: {r['title']}" if args.druki else f"{r['date']} ({r['sitting']}. pos.) {r['name']}"
        print(f"\n{head}\n  {snippet(r['text'], query)}")


if __name__ == "__main__":
    main(sys.argv[1:])
