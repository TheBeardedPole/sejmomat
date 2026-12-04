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


def print_input(root):
    """The print's text to summarise: all of it if short, else its opening and justification."""
    path = ROOT / "data" / "prints" / f"{root}.txt"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if len(text) <= MAX_CHARS:
        return text
    head = text[:HEAD_CHARS]
    # the justification: the first "UZASADNIENIE" heading after the opening
    m = re.search(r"^\s*U\s?Z\s?A\s?S\s?A\s?D\s?N\s?I\s?E\s?N\s?I\s?E\s*$", text[HEAD_CHARS:], re.M)
    rest = text[HEAD_CHARS + m.start():] if m else text[HEAD_CHARS:]
    return head + "\n\n[…]\n\n" + rest[:MAX_CHARS - HEAD_CHARS]


def tidy(s):
    s = re.sub(r"\s*[—–]\s*", ", ", s.strip())
    return re.sub(r"\s+", " ", s)


def summarize(root, claude="claude"):
    """{"summary", "points", "who", "insufficient", "model", "date"} for print `root`, or raises."""
    text = print_input(root)
    if len(text) < MIN_CHARS:
        return {"summary": "", "points": [], "who": "", "insufficient": True, "model": MODEL_NAME,
                "date": date.today().isoformat()}
    prompt = f"Druk nr {root}: {print_title(root)}\n\nTekst druku:\n\n{text}"
    cmd = [claude, "-p", "--model", MODEL, "--tools", "", "--output-format", "json",
           "--json-schema", json.dumps(SCHEMA), "--system-prompt", SYSTEM,
           "--no-session-persistence", "--disable-slash-commands", "--strict-mcp-config"]
    env = dict(os.environ)
    run = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=TIMEOUT,
                         cwd="/tmp", env=env)
    if run.returncode != 0:
        raise RuntimeError(f"claude -p exited {run.returncode}: {(run.stderr or run.stdout)[-500:]}")
    out = json.loads(run.stdout)
    if out.get("is_error"):
        raise RuntimeError(f"claude -p: {str(out.get('result'))[:500]}")
    got = out.get("structured_output")
    if not isinstance(got, dict):
        raw = re.sub(r"^```(json)?|```$", "", (out.get("result") or "").strip(), flags=re.M).strip()
        got = json.loads(raw)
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
