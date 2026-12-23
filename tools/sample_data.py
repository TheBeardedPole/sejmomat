"""The sample of the Sejm's data the tests and the pull requests' build use (docs/dane.md, B 4): a few sittings with
their votes and ballots, the transcripts of their days, the prints their votes and agendas name with the processes
those prints are in, and what else falls in their dates (committee meetings, questions). The lists that are small
(MPs, clubs, committees, earlier terms, RCL, consultations) are kept whole.

    python tools/sample_data.py [--sittings 71,72] [out]          # out: tests/sample/data

It reads through the data layer, so from data/ or the database SEJMOMAT_DB names, and writes the files' layout.
Build from it with SEJMOMAT_DATA=tests/sample/data python -m sejmomat build.
"""
import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sejmomat import config, store   # noqa: E402
from sejmomat.refs import prints_in_title   # noqa: E402

OUT = config.ROOT / "tests" / "sample" / "data"
# The two latest sittings with their transcripts: a fortnight of committee meetings and questions between them.
SITTINGS = (71, 72)
WHOLE = ("mps", "clubs", "committees", "past_terms", "rcl", "consultations")
TEXT_LIMIT = 300_000   # a print's or passed act's text longer than this is left out (the budget's run to megabytes); its record stays


def _days(sitting):
    return sorted({v["date"][:10] for v in sitting["votings"]})


def asked():
    """The votes what we keep by hand asks about (the Kompas's questions): the build stops on one it cannot find, so
    the sample holds them too, each sitting of theirs with only them."""
    from sejmomat import kompas
    doc = kompas.load()
    ids = {q["id"] for q in doc.get("questions") or []} | set(doc.get("budget") or [])
    ids |= {q["id"] for d in kompas.sittings() for q in d["questions"]}
    return {tuple(map(int, i.split("-"))) for i in ids}


def gather(numbers):
    """Everything the sample holds, read through the data layer: {kind: …}."""
    numbers, wanted = set(numbers), asked()
    sittings = []
    for s in store.sittings():
        if s["sitting"] not in numbers:
            s = dict(s, votings=[v for v in s["votings"] if (s["sitting"], int(v["votingNumber"])) in wanted])
        if s["votings"]:
            sittings.append(s)
    whole = [s for s in sittings if s["sitting"] in numbers]
    latest = max(v["date"][:10] for s in store.sittings() for v in s["votings"])
    proceedings = [p for p in store.document("proceedings", [])   # the sample's sittings, and those still to come
                   if p["number"] in numbers or p.get("current") or max(p.get("dates") or [""]) > latest]
    days = sorted({d for s in whole for d in _days(s)} | {d for p in proceedings if p["number"] in numbers
                                                             for d in p.get("dates", [])})
    first, last = days[0], days[-1]

    prints = set()
    for s in whole:
        for v in s["votings"]:
            prints |= {str(n) for n in prints_in_title(v.get("title"))}
    for p in proceedings:
        prints |= {str(n) for n in _agenda_prints(p.get("agenda"))}
    processes = store.document("processes", {})
    chosen = {k: p for k, p in processes.items()
              if prints & {str(n) for n in p.get("prints") or []} or str(p.get("number")) in prints}
    for p in chosen.values():
        prints |= {str(n) for n in p.get("prints") or []}
    for num in list(prints):   # the bill a report or an amendment belongs to
        meta = store.print_meta(num) or {}
        prints |= {str(n) for n in meta.get("processPrint") or []}
    held = set(store.print_numbers())
    prints = sorted(prints & held, key=lambda n: (len(n), n))

    vetoes = {k: v for k, v in store.document("vetoes", {}).items() if str(v.get("process")) in chosen or k in prints}
    meetings = {code: [m for m in ms if first <= (m.get("date") or "") <= last]
                for code, ms in store.document("committee_sittings", {}).items()}
    questions = {kind: [q for q in qs if first <= (q.get("received") or q.get("sent") or "")[:10] <= last]
                 for kind, qs in store.document("questions", {}).items()}
    return {
        "numbers": sorted(numbers), "whole": {name: store.document(name) for name in WHOLE},
        "sittings": sittings, "proceedings": proceedings, "processes": chosen, "vetoes": vetoes,
        "committee_sittings": meetings, "questions": questions,
        "speeches": [d for day in days for d in store.speech_days_on(day)],
        "prints": [(n, store.print_meta(n), store.print_text(n), store.print_docx(n)) for n in prints],
        "passed": [(store.passed_meta(r), store.passed_text(r)) for r in store.passed_roots() if r in chosen],
        "missing": [n for n in store.missing_prints() if n in prints],
    }


def _agenda_prints(agenda):
    """Print numbers an agenda's text names ("druk nr 3278", "druki nr 12 i 34")."""
    if not agenda:
        return set()
    text = agenda if isinstance(agenda, str) else str(agenda)
    return set(prints_in_title(text))


def write(got, out):
    """Writes it through the data layer, into `out` in the files' layout."""
    if out.exists():
        shutil.rmtree(out)
    store.DATABASE, store.DATA = "", out
    for name, obj in got["whole"].items():
        store.write_document(name, obj)
    for name in ("proceedings", "processes", "vetoes", "committee_sittings", "questions"):
        store.write_document(name, got[name])
    for s in got["sittings"]:
        store.write_sitting(s)
    for d in got["speeches"]:
        store.write_speech_day(d)
    left = []
    for num, meta, text, docx in got["prints"]:
        store.write_print(num, meta)
        if text is not None and len(text) <= TEXT_LIMIT:
            store.write_print_text(num, text)
        elif text is not None:
            left.append(num)
        if docx:
            store.write_print_docx(num, docx)
    for meta, text in got["passed"]:
        if len(text) <= TEXT_LIMIT:
            store.write_passed(meta, text)
        else:
            left.append(f"u3:{meta['process']}")
    store._write_json(out / "_sample.json", {"sittings": got["numbers"], "made": store.now()[:10]})
    if got["missing"]:
        store.write_missing_prints(got["missing"])
    return left


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", nargs="?", type=Path, default=OUT)
    ap.add_argument("--sittings", default=",".join(map(str, SITTINGS)))
    a = ap.parse_args(argv)
    got = gather(int(n) for n in a.sittings.split(","))
    left = write(got, a.out)
    size = sum(p.stat().st_size for p in a.out.rglob("*") if p.is_file())
    print(f"{len(got['sittings'])} sittings (whole: {a.sittings}), {sum(len(s['votings']) for s in got['sittings'])} votes, "
          f"{len(got['speeches'])} transcript days, {len(got['prints'])} prints ({len(left)} texts left out as too "
          f"long: {', '.join(left) or 'none'}), {len(got['processes'])} processes: {size / 1e6:.1f} MB in {a.out}")


if __name__ == "__main__":
    main()
