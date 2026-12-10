"""A Kompas question set for one sitting (data/kompas_sittings/<N>.json), written after the sitting by the
Discord bot (tools/discord/bot.py, approved by the owner there) or by hand:

    python tools/kompas_sitting.py 72                 # writes data/kompas_sittings/72.json and prints a preview
    python tools/kompas_sitting.py 72 --out /tmp/x.json

Reads only what sejmomat.pl publishes (api/v1/sittings/<N>.json, api/v1/votes/<N>/<n>.json, dane/kompas.json,
dane/debaty/<bill>.json) and the repo's data/ai/bills.json, so it runs on the stream's VPS without a build.

- Questions: the sitting's contested votes on whole laws (the vote on the whole of a law, a veto override, a motion
  to reject a bill; at least MIN_SIDE votes on each side), one per bill (the decision: the whole or the veto before a
  rejection, the latest when repeated). A vote already in the main set keeps its question there. Sonnet words each
  question about the law itself ("Tak" = for the law), a short label and an explanation (what "Tak" means).
- Stances, with the votes as the source of truth: each club's position and counts come from the ballots (clubs as
  now, as on the Kompas page). Up to SPEECHES_PER_CLUB speeches per club on the bill (this sitting and the EARLIER
  ones before it) are classified (for / against / mixed / none, a word-for-word quote); a quote is offered only if
  its MP voted as their club did and the speech points the same way. Sonnet writes the reasons; a second pass checks
  every reason against the position, and those flagged are dropped (a club left without one gets a reason from its
  vote alone, marked "(wnioskowane)").
"""
import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

ROOT = Path(os.environ.get("SEJMOMAT_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT))
from sejmomat.kompas import COHESION, FLIP, flipped  # noqa: E402

SITE = os.environ.get("SEJMOMAT_SITE", "https://sejmomat.pl")
OUT_DIR = ROOT / "data" / "kompas_sittings"
MODEL = os.environ.get("SEJMOMAT_AI_MODEL", "claude-sonnet-5-5")
MODEL_NAME = os.environ.get("SEJMOMAT_AI_MODEL_NAME", "Claude Sonnet 5.5")
CLAUDE = os.environ.get("CLAUDE_BIN", "claude")
MIN_SIDE = 30            # votes on each side for a vote to be a question
SPEECHES_PER_CLUB = 3    # speeches classified per club and bill (the longest)
EARLIER = 2              # sittings before this one whose debate on the bill counts
MAX_CHARS = 6000         # of one speech sent to the classifier (opening and close kept)
TIMEOUT = 900
WORKERS = int(os.environ.get("SEJMOMAT_AI_WORKERS", "4"))   # `claude -p` at once (the bot on the VPS: 2)
KINDS = {"final": 0, "veto": 0, "reject_bill": 1}   # priority within a bill: the decision before a rejection motion
KIND_WORDS = {"final": "głosowanie nad całością projektu", "veto": "głosowanie nad odrzuceniem weta Prezydenta (za = ustawa mimo weta)",
              "reject_bill": "głosowanie nad wnioskiem o odrzucenie projektu (za = odrzucić projekt)"}
W = {"Y": "Za", "N": "Przeciw", "A": "Wstrzymał się"}
CW = {"Y": "za", "N": "przeciw", "A": "wstrz."}
CODE = {"yes": "Y", "no": "N", "abstain": "A"}


def get(path):
    req = urllib.request.Request(f"{SITE}/{path}", headers={"User-Agent": "sejmomat-kompas/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def tidy(s):
    return re.sub(r"\s+", " ", re.sub(r"\s*[—–]\s+", ", ", (s or "").strip()))


def claude(system, schema, prompt):
    cmd = [CLAUDE, "-p", "--model", MODEL, "--tools", "", "--output-format", "json", "--json-schema", json.dumps(schema),
           "--system-prompt", system, "--no-session-persistence", "--disable-slash-commands", "--strict-mcp-config"]
    run = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=TIMEOUT, cwd="/tmp")
    if run.returncode != 0:
        raise RuntimeError(f"claude -p exited {run.returncode}: {(run.stderr or run.stdout)[-400:]}")
    out = json.loads(run.stdout)
    if out.get("is_error"):
        raise RuntimeError(f"claude -p: {str(out.get('result'))[:400]}")
    got = out.get("structured_output")
    if not isinstance(got, dict):
        got = json.loads(re.sub(r"^```(json)?|```$", "", (out.get("result") or "").strip(), flags=re.M).strip())
    return got


def batches(items, n):
    return [items[k:k + n] for k in range(0, len(items), n)]


# --- the votes

def choose(sitting):
    """The sitting's whole-law votes that become questions, in the order they were taken."""
    best = {}
    for v in get(f"api/v1/sittings/{sitting}.json"):
        kind = (v.get("motion") or ("",))[0] if isinstance(v.get("motion"), list) else v.get("motion")
        if kind not in KINDS:
            continue
        title = v.get("title") or ""
        if kind == "final" and (not re.search(r"projek\w*\s+ustaw", title, re.I) or re.search(r"projek\w*\s+uchwał", title, re.I)):
            continue
        t = v.get("totals") or {}
        if min(t.get("yes", 0), t.get("no", 0)) < MIN_SIDE:
            continue
        key = v.get("bill") or title
        rank = (KINDS[kind], -v["votingNumber"])   # the decision first, then the latest
        if key not in best or rank < best[key][0]:
            best[key] = (rank, v)
    chosen = sorted((v for _, v in best.values()), key=lambda v: v["votingNumber"])
    return [get(f"api/v1/votes/{sitting}/{v['votingNumber']}.json") for v in chosen]


def positions(vote, mps):
    """{mp id: Y/N/A} in the question's terms (flipped for a motion to reject)."""
    flip = flipped(vote)
    out = {}
    for groups in (vote.get("ballots") or {}).values():
        for k, ids in groups.items():
            if CODE.get(k):
                for mp in ids:
                    if mp in mps:
                        out[mp] = FLIP[CODE[k]] if flip else CODE[k]
    return out


def club_rows(pos, kompas):
    """Each sitting club's line and counts, as the Kompas page computes them (sejmomat/kompas.line)."""
    rows = []
    for c in kompas["clubs"]:
        cnt = Counter(pos[m["i"]] for m in kompas["mps"] if m["c"] == c["id"] and m["i"] in pos)
        if not cnt:
            continue
        k = max("YNA", key=lambda x: cnt[x])
        line = k if cnt[k] / sum(cnt.values()) >= COHESION else "-"
        tally = ", ".join(f"{CW[x]} {n}" for x, n in cnt.most_common())
        rows.append({"club": c["id"], "name": c["name"], "line": line,
                     "pos": (W.get(line) or "Podzielony") + ("" if len(cnt) == 1 else f" ({tally})")})
    return rows


# --- questions

Q_SYSTEM = """Jesteś redaktorem serwisu sejmomat.pl i piszesz pytania do Kompasu sejmowego: czytelnik odpowiada Tak / Nie / \
Wstrzymuję się, a potem widzi, z którymi posłami i klubami głosowałby tak samo. Każde pytanie dotyczy samej ustawy: "Tak" \
zawsze znaczy poparcie ustawy (także gdy w Sejmie głosowano wniosek o jej odrzucenie albo odrzucenie weta Prezydenta).

Pola:
- q: jedno pytanie zaczynające się od "Czy", prostym językiem, o tym, co ustawa realnie zmienia (np. "Czy obniżyć i uprościć \
składkę zdrowotną przedsiębiorców?"), nie tytuł ustawy. Najwyżej 160 znaków.
- short: krótka etykieta, 2–5 słów (np. "Niższa składka zdrowotna firm").
- explain: 2–4 zdania: co ustawa zmienia, co znaczy "Tak" (przy wniosku o odrzucenie: "Tak" = za dalszymi pracami nad \
projektem; przy wecie: "Tak" = ustawa mimo weta), czym uzasadniają ją autorzy. Bez wyniku głosowania, bez ocen.
Neutralnie, bez długich myślników (—). Odpowiadasz wyłącznie obiektem JSON z listą "items", z tym samym "id"."""
Q_SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
    "id": {"type": "string"}, "q": {"type": "string"}, "short": {"type": "string"}, "explain": {"type": "string"}},
    "required": ["id", "q", "short", "explain"]}}}, "required": ["items"]}


def word_questions(votes, bills):
    items = []
    for v in votes:
        ai = bills.get(v.get("bill")) or {}
        items.append({"id": f"{v['sitting']}-{v['votingNumber']}", "tytuł": v.get("agenda") or v.get("title"),
                      "głosowanie": KIND_WORDS[v["motion"][0] if isinstance(v["motion"], list) else v["motion"]],
                      "streszczenie projektu (AI)": ai.get("summary"), "najważniejsze zmiany": ai.get("points")})
    got = claude(Q_SYSTEM, Q_SCHEMA, json.dumps(items, ensure_ascii=False))
    return {it["id"]: {"q": tidy(it["q"]), "short": tidy(it["short"]), "explain": tidy(it["explain"])} for it in got["items"]}


# --- speeches

S_SYSTEM = """Jesteś redaktorem serwisu sejmomat.pl. Dostajesz wystąpienia posłów w Sejmie na temat konkretnego \
projektu ustawy. Dla każdego ustalasz, jakie stanowisko wobec SAMEGO PROJEKTU wynika z wystąpienia.

stance:
- "for": mówca popiera projekt (zapowiada głosowanie za, chwali go, broni go przed krytyką).
- "against": mówca jest przeciw projektowi (zapowiada głosowanie przeciw lub wniosek o odrzucenie, ocenia go jako szkodliwy).
- "mixed": mówca krytykuje ważne części, ale też coś popiera, albo stawia warunki, albo jego stanowisko jest niejasne.
- "none": z wystąpienia nie wynika stanowisko wobec projektu (samo pytanie, procedura, inny temat, polemika bez oceny projektu).

Zasady: oceniasz tylko tekst, nie przynależność klubową; atak na rząd to jeszcze nie stanowisko wobec projektu; "za mało, \
chcemy więcej" przy poparciu celu to "mixed"; poparcie wniosku o odrzucenie to "against"; przy wecie Prezydenta obrona \
ustawy to "for", poparcie weta to "against". quote: jedno lub dwa zdania skopiowane z wystąpienia DOSŁOWNIE, znak w znak, \
najwyżej 300 znaków, najlepiej pokazujące stanowisko; przy "none" pusty napis.
Odpowiadasz wyłącznie obiektem JSON z listą "items", z tym samym "id"."""
S_SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
    "id": {"type": "string"}, "stance": {"type": "string", "enum": ["for", "against", "mixed", "none"]}, "quote": {"type": "string"}},
    "required": ["id", "stance", "quote"]}}}, "required": ["items"]}


def cut(text):
    text = norm(text)
    return text if len(text) <= MAX_CHARS else text[:MAX_CHARS // 2] + " […] " + text[-MAX_CHARS // 2:]


def speeches(vote, kompas):
    """The speeches to classify: up to SPEECHES_PER_CLUB per club (the longest), MPs sitting now, this sitting and EARLIER."""
    try:
        debate = get(f"dane/debaty/{vote['bill']}.json") if vote.get("bill") else []
    except OSError:
        debate = []
    club = {m["i"]: m["c"] for m in kompas["mps"]}
    by_mp = defaultdict(list)
    for s in debate:
        if s.get("mp") in club and vote["sitting"] - EARLIER <= (s.get("sitting") or 0) <= vote["sitting"] and norm(s.get("text")):
            by_mp[s["mp"]].append(s["text"])
    per_club = defaultdict(list)
    for mp, texts in by_mp.items():
        per_club[club[mp]].append((mp, cut("\n\n".join(texts))))
    vid = f"{vote['sitting']}-{vote['votingNumber']}"
    return [{"id": f"{mp}:{vid}", "mp": mp, "vid": vid, "text": text, "title": vote.get("agenda") or vote.get("title"),
             "kind": vote["motion"][0] if isinstance(vote["motion"], list) else vote["motion"]}
            for got in per_club.values() for mp, text in sorted(got, key=lambda x: -len(x[1]))[:SPEECHES_PER_CLUB]]


def classify(pairs):
    def one(batch):
        prompt = "\n\n".join(f"### id: {p['id']}\nProjekt: {p['title']}\nRozstrzygające głosowanie: {KIND_WORDS[p['kind']]}\n"
                             f"Wystąpienie posła:\n{p['text']}" for p in batch)
        got = claude(S_SYSTEM, S_SCHEMA, prompt)
        by = {p["id"]: p for p in batch}
        out = {}
        for it in got.get("items", []):
            p = by.get(it.get("id"))
            if p:
                quote = norm(it.get("quote"))
                out[p["id"]] = {"stance": it.get("stance"), "quote": quote if quote and quote in p["text"] else ""}
        return out
    result = {}
    with ThreadPoolExecutor(WORKERS) as pool:
        for got in pool.map(one, batches(pairs, 15)):
            result.update(got)
    return result


# --- reasons, with the votes as the source of truth

R_SYSTEM = """Jesteś redaktorem Sejmomatu. Dla każdego pytania kompasu i każdego klubu na liście napisz 1–2 krótkie powody \
(po polsku), DLACZEGO klub zagłosował tak, jak podano w polu "pos". Głosowanie jest jedynym źródłem prawdy: "pos" jest \
ustalone z głosów i odnosi się do pytania ("Za" = za tym, o co pyta pytanie, także gdy w Sejmie głosowano wniosek o \
odrzucenie). Każdy powód musi uzasadniać właśnie to stanowisko, nigdy przeciwne. Przy "Podzielony" lub mieszanych głosach \
opisz podział. Cytaty ("quotes") pasują już kierunkiem do głosu klubu: użyj najlepszego dosłownie, w cudzysłowie „…”, z \
nazwiskiem w nawiasie; nie zmieniaj słów w cudzysłowie. Bez cytatu podaj powód wynikający ze znanego stanowiska klubu lub \
logiki koalicja/opozycja i dopisz na końcu „(wnioskowane)”. Każdy klub osobno, bez odwołań do innych klubów („jak wyżej”), \
bez długich myślników (—), bez wstępów."""
R_SCHEMA = {"type": "object", "properties": {"questions": {"type": "array", "items": {"type": "object", "properties": {
    "id": {"type": "string"}, "clubs": {"type": "array", "items": {"type": "object", "properties": {
        "club": {"type": "string"}, "why": {"type": "array", "items": {"type": "string"}}}, "required": ["club", "why"]}}},
    "required": ["id", "clubs"]}}}, "required": ["questions"]}

V_SYSTEM = """Sprawdzasz kompas sejmowy. Dla każdego pytania dostajesz stanowisko każdego klubu ("pos", ustalone z głosowania, \
odnosi się do pytania: "Za" = za tym, o co pyta pytanie) i powody. Wskaż KAŻDY powód, który: uzasadnia stanowisko przeciwne \
do "pos", przeczy wynikowi głosowania lub faktom z opisu, albo nie pasuje do pytania, albo cytuje deklarację innego klubu niż \
ten, któremu jest przypisany. Nie oceniaj stylu. Jeśli wszystko pasuje, zwróć pustą listę."""
V_SCHEMA = {"type": "object", "properties": {"flags": {"type": "array", "items": {"type": "object", "properties": {
    "id": {"type": "string"}, "club": {"type": "string"}, "reason": {"type": "integer"}, "note": {"type": "string"}},
    "required": ["id", "club", "reason", "note"]}}}, "required": ["flags"]}

F_SYSTEM = """Dla każdego wpisu napisz jeden krótki powód (po polsku), dlaczego klub zagłosował tak, jak podano w "pos" \
(ustalone z głosowania; "Za" = za tym, o co pyta pytanie). Powód musi uzasadniać właśnie to stanowisko. Bez cytatów; zakończ \
dopiskiem „(wnioskowane)”. Bez długich myślników."""
F_SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
    "key": {"type": "string"}, "why": {"type": "string"}}, "required": ["key", "why"]}}}, "required": ["items"]}


def reasons(items):
    """{qid: [{"who", "pos", "why"}]} for items [{"id", "q", "flip", "outcome", "about", "clubs": [{club, name, pos, quotes}]}]."""
    out = {}
    def write(batch):
        prompt = json.dumps([{**{k: it[k] for k in ("id", "q", "flip", "outcome", "about")},
                              "clubs": [{k: c[k] for k in ("club", "name", "pos", "quotes")} for c in it["clubs"]]} for it in batch],
                            ensure_ascii=False)
        return claude(R_SYSTEM, R_SCHEMA, prompt)["questions"]
    with ThreadPoolExecutor(WORKERS) as pool:
        got = [q for b in pool.map(write, batches(items, 8)) for q in b]
    by = {it["id"]: it for it in items}
    for g in got:
        it = by.get(g["id"])
        if not it:
            continue
        why = {c["club"]: [tidy(b) for b in c["why"]] for c in g["clubs"]}
        out[it["id"]] = [{"who": c["name"], "pos": c["pos"], "why": why.get(c["club"], [])} for c in it["clubs"]]
    # the second look: every reason against its position
    check = [{"id": i, "q": by[i]["q"], "w Sejmie": "wniosek o odrzucenie (stanowiska odwrócone na pytanie)" if by[i]["flip"] else "głosowanie wprost",
              "wynik": by[i]["outcome"], "opis": by[i]["about"][:400],
              "kluby": [{"club": g["who"], "pos": g["pos"], "powody": {str(k): b for k, b in enumerate(g["why"])}} for g in gs]}
             for i, gs in out.items()]
    with ThreadPoolExecutor(WORKERS) as pool:
        flags = [f for b in pool.map(lambda b: claude(V_SYSTEM, V_SCHEMA, json.dumps(b, ensure_ascii=False))["flags"], batches(check, 10)) for f in b]
    for f in flags:
        for g in out.get(f["id"], []):
            if g["who"] == f["club"] and 0 <= f["reason"] < len(g["why"]):
                g["why"][f["reason"]] = None
    for gs in out.values():
        for g in gs:
            g["why"] = [b for b in g["why"] if b]
    empty = [{"key": f"{i}|{g['who']}", "pytanie": by[i]["q"], "opis": by[i]["about"][:500], "klub": g["who"], "pos": g["pos"]}
             for i, gs in out.items() for g in gs if not g["why"]]
    if empty:
        for it in claude(F_SYSTEM, F_SCHEMA, json.dumps(empty, ensure_ascii=False))["items"]:
            i, who = it["key"].split("|", 1)
            for g in out.get(i, []):
                if g["who"] == who:
                    g["why"] = [tidy(it["why"])]
    return out, len(flags)


# --- the set

def make(sitting, log=print):
    kompas = get("dane/kompas.json")
    main_ids = {q["id"] for q in kompas["questions"] if q.get("tier") in (1, 2, 3)}
    bills = json.loads((ROOT / "data" / "ai" / "bills.json").read_text(encoding="utf-8"))
    votes = choose(sitting)
    log(f"sitting {sitting}: {len(votes)} whole-law votes")
    if not votes:
        return {"sitting": sitting, "questions": [], "stances": {}}
    mps = {m["i"] for m in kompas["mps"]}
    new = [v for v in votes if f"{v['sitting']}-{v['votingNumber']}" not in main_ids]
    worded = word_questions(new, bills) if new else {}
    main_q = {q["id"]: q for q in kompas["questions"]}
    questions, items = [], []
    for v in votes:
        vid = f"{v['sitting']}-{v['votingNumber']}"
        q = worded.get(vid) or {k: main_q[vid].get(k) for k in ("q", "short", "explain")}
        questions.append({"id": vid, **q})
        pos = positions(v, mps)
        items.append({"id": vid, "vote": v, "q": q["q"], "flip": flipped(v), "outcome": v.get("outcome") or (v.get("result") or {}).get("label", ""),
                      "about": q.get("explain") or "", "pos": pos, "clubs": club_rows(pos, kompas)})
    # speeches: only for clubs that spoke; a quote only if its MP voted with the club and points the same way
    pairs = [p for it in items for p in speeches(it["vote"], kompas)]
    log(f"classifying {len(pairs)} speeches")
    stances = classify(pairs) if pairs else {}
    names = {m["i"]: m["n"] for m in kompas["mps"]}
    club = {m["i"]: m["c"] for m in kompas["mps"]}
    for it in items:
        for c in it["clubs"]:
            want = {"Y": {"for"}, "N": {"against"}}.get(c["line"], {"for", "against", "mixed"})
            c["quotes"] = [f"„{s['quote'][:240]}” ({names[int(pid.split(':')[0])]})" for pid, s in stances.items()
                           if pid.endswith(":" + it["id"]) and s["quote"] and s["stance"] in want
                           and club.get(int(pid.split(":")[0])) == c["club"]
                           and (c["line"] not in "YNA" or it["pos"].get(int(pid.split(":")[0])) == c["line"])][:3]
    log("writing reasons")
    why, flagged = reasons(items)
    log(f"{flagged} reasons dropped by the check")
    dates = sorted({v["date"][:10] for v in votes})
    return {"sitting": sitting, "dates": dates, "model": MODEL_NAME, "date": date.today().isoformat(),
            "questions": questions, "stances": why,
            "_about": "Kompas: zestaw pytań z jednego posiedzenia (tools/kompas_sitting.py). Pytania i wyjaśnienia napisał model "
                      "językowy; stanowiska klubów i liczby głosów wynikają z głosowań, powody sprawdzone drugim przebiegiem."}


def preview(doc):
    lines = [f"# Kompas: posiedzenie {doc['sitting']} ({len(doc['questions'])} pytań)", ""]
    for q in doc["questions"]:
        lines += [f"## {q['short']}  ({q['id']})", f"**{q['q']}**", "", q.get("explain") or "", ""]
        for g in doc["stances"].get(q["id"], []):
            lines.append(f"- **{g['who']}: {g['pos']}**")
            lines += [f"  - {b}" for b in g["why"]]
        lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sitting", type=int)
    ap.add_argument("--out")
    a = ap.parse_args()
    doc = make(a.sitting, log=lambda m: print(m, file=sys.stderr))
    out = Path(a.out) if a.out else OUT_DIR / f"{a.sitting}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(preview(doc))
    print(f"\nwritten {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
