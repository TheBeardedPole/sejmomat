"""An AI summary of one bill from its print, in the shape of data/ai/bills.json, written by
`claude -p` (Claude Code signed in on this machine; no tools, nothing saved). Used by
tools/discord/bot.py after the owner approves a request; runnable by hand to check a print:

    python tools/discord/summarize.py 3278          # prints the JSON, writes nothing

Same input as the first run's subagents: the print's opening and its justification, at most
MAX_CHARS characters (data/prints/<root>.txt)."""
import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(os.environ.get("SEJMOMAT_ROOT") or Path(__file__).resolve().parents[2])
MAX_CHARS = 40_000
HEAD_CHARS = 12_000
MIN_CHARS = 1_500          # the build's AI_MIN_TEXT: below this a print is a cover letter
MODEL = os.environ.get("SEJMOMAT_AI_MODEL", "claude-sonnet-5-5")
MODEL_NAME = os.environ.get("SEJMOMAT_AI_MODEL_NAME", "Claude Sonnet 5.5")   # shown on the site
CHECK_MODEL = os.environ.get("SEJMOMAT_AI_CHECK_MODEL", "claude-opus-5-6")   # the second reading (check): Sonnet 5.5 missed
                                                                                # a reversed change that this one finds
CHECK_CHARS = 160_000      # it reads more of the print than the summary was written from
TIMEOUT = 300

SYSTEM = """Jesteś redaktorem serwisu sejmomat.pl. Piszesz streszczenia projektów ustaw i uchwał \
dla zwykłych czytelników: prostym językiem, neutralnie, bez własnych ocen.

Zasady:
- Opisujesz projekt w wersji złożonej do Sejmu, nie jego dalsze losy.
- Twierdzenia i uzasadnienia autorów przypisujesz im ("Autorzy projektu wskazują, że…"), nie podajesz ich jako faktów.
- Podajesz konkrety: kwoty, terminy, progi, kogo dotyczą zmiany. Piszesz tylko to, co wynika z tekstu; niczego nie zgadujesz.
- Jeśli z tekstu wynika, kto złożył projekt (rząd, posłowie, obywatele, Senat, Prezydent, komisja), mówisz to w pierwszym zdaniu.
- Nie używasz długich myślników (—, –) w zdaniach: zamiast nich dwukropek, przecinek albo kropka.

Pola odpowiedzi:
- summary: 2–3 zdania: co projekt zmienia i czym uzasadniają to autorzy.
- points: 3–6 najważniejszych zmian, każda w jednym lub dwóch zdaniach.
- who: jedno zdanie: kogo projekt dotyczy najbardziej.
- insufficient: true, jeśli tekst to tylko pismo przewodnie, załącznik albo nie ma w nim treści projektu; wtedy pozostałe pola zostaw puste.

Odpowiadasz wyłącznie obiektem JSON."""

SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "points": {"type": "array", "items": {"type": "string"}},
        "who": {"type": "string"},
        "insufficient": {"type": "boolean"},
    },
    "required": ["summary", "points", "who", "insufficient"],
}


def print_title(root):
    path = ROOT / "data" / "prints" / f"{root}.json"
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return (meta.get("title") or "").strip() if isinstance(meta, dict) else ""


def print_input(root, limit=MAX_CHARS):
    """The print's text to summarise: all of it if short, else its opening and justification."""
    path = ROOT / "data" / "prints" / f"{root}.txt"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if len(text) <= limit:
        return text
    share = HEAD_CHARS * limit // MAX_CHARS
    head = text[:share]
    # the justification: the first "UZASADNIENIE" heading after the opening
    m = re.search(r"^\s*U\s?Z\s?A\s?S\s?A\s?D\s?N\s?I\s?E\s?N\s?I\s?E\s*$", text[share:], re.M)
    rest = text[share + m.start():] if m else text[share:]
    return head + "\n\n[…]\n\n" + rest[:limit - share]


def tidy(s):
    s = re.sub(r"(?<=\d)\s*[—–]\s*(?=\d)", "–", s.strip())   # a range keeps its dash: "2027, 2036" is two years
    s = re.sub(r"\s*(?:—|–(?!\d)|(?<!\d)–)\s*", ", ", s)
    return re.sub(r"\s+", " ", s)


CHECK_SYSTEM = """Sprawdzasz streszczenie druku sejmowego z tekstem źródłowym. Dla każdego twierdzenia znajdź w tekście \
przepis albo zdanie uzasadnienia, na którym się opiera, i porównaj je dosłownie.

Szukasz wyłącznie błędów rzeczowych: liczb, dat, kar, terminów, podmiotów, warunków, które zniknęły albo dotyczą czegoś \
innego, oraz kierunku zmiany: czy przepis obejmuje, czy zwalnia, dodaje czy usuwa, zakazuje czy pozwala. Sprawdź kierunek \
każdej zmiany osobno, także wspomnianej w nawiasie. Nie zgłaszasz stylu ani tego, że czegoś w streszczeniu nie ma. Tekst \
bywa skrócony w miejscu "[…]": brak potwierdzenia zgłaszasz tylko wtedy, gdy tekst mówi coś innego.

Odpowiadasz wyłącznie obiektem JSON: errors, a w nim claim (cytat ze streszczenia), source (cytat ze źródła), why (jedno \
krótkie zdanie po polsku). Bez błędów: pusta lista."""

CHECK_SCHEMA = {
    "type": "object",
    "properties": {"errors": {"type": "array", "items": {
        "type": "object", "properties": {k: {"type": "string"} for k in ("claim", "source", "why")},
        "required": ["claim", "source", "why"]}}},
    "required": ["errors"],
}


def ask(prompt, system, schema, claude="claude", model=MODEL):
    """The object `claude -p` answers with, in the shape of `schema`."""
    cmd = [claude, "-p", "--model", model, "--tools", "", "--output-format", "json",
           "--json-schema", json.dumps(schema), "--system-prompt", system,
           "--no-session-persistence", "--disable-slash-commands", "--strict-mcp-config"]
    run = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=TIMEOUT, cwd="/tmp", env=dict(os.environ))
    if run.returncode != 0:
        raise RuntimeError(f"claude -p exited {run.returncode}: {(run.stderr or run.stdout)[-500:]}")
    out = json.loads(run.stdout)
    if out.get("is_error"):
        raise RuntimeError(f"claude -p: {str(out.get('result'))[:500]}")
    got = out.get("structured_output")
    if not isinstance(got, dict):
        raw = re.sub(r"^```(json)?|```$", "", (out.get("result") or "").strip(), flags=re.M).strip()
        got = json.loads(raw)
    return got


def check(root, result, claude="claude"):
    """What a second reading finds wrong in a summary: ["„claim”: why"], for the owner to weigh before publishing."""
    text = json.dumps({k: result[k] for k in ("summary", "points", "who")}, ensure_ascii=False, indent=1)
    got = ask(f"STRESZCZENIE:\n{text}\n\nTEKST DRUKU {root}:\n\n{print_input(root, CHECK_CHARS)}", CHECK_SYSTEM, CHECK_SCHEMA,
              claude, CHECK_MODEL)
    return [f"„{e['claim'].strip()[:160]}”: {e['why'].strip()}" for e in got.get("errors") or []]


def summarize(root, claude="claude"):
    """{"summary", "points", "who", "insufficient", "model", "date"} for print `root`, or raises."""
    text = print_input(root)
    if len(text) < MIN_CHARS:
        return {"summary": "", "points": [], "who": "", "insufficient": True, "model": MODEL_NAME,
                "date": date.today().isoformat()}
    prompt = f"Druk nr {root}: {print_title(root)}\n\nTekst druku:\n\n{text}"
    got = ask(prompt, SYSTEM, SCHEMA, claude)
    result = {
        "summary": tidy(got.get("summary") or ""),
        "points": [tidy(p) for p in got.get("points") or [] if str(p).strip()][:6],
        "who": tidy(got.get("who") or ""),
        "insufficient": bool(got.get("insufficient")),
        "model": MODEL_NAME, "date": date.today().isoformat(),
    }
    if not result["insufficient"] and (not result["summary"] or len(result["points"]) < 2):
        raise RuntimeError("the model's answer has no summary or too few points")
    return result


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    print(json.dumps(summarize(sys.argv[1]), ensure_ascii=False, indent=1))
