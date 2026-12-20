"""A Kompas question set for one sitting (data/kompas_sittings/<N>.json), written after the sitting by the
Discord bot (tools/discord/bot.py, approved by the owner there) or by hand:

    python tools/kompas_sitting.py 72                 # writes data/kompas_sittings/72.json and prints a preview
    python tools/kompas_sitting.py 72 --out /tmp/x.json

Reads only what sejmomat.pl publishes (api/v1/sittings/<N>.json, api/v1/votes/<N>/<n>.json, dane/kompas.json,
dane/debaty/<bill>.json) and the repo's data/ai/bills.json and data/prints, so it runs on the stream's VPS without a build.

- Laws: the sitting's contested votes on whole laws (the vote on the whole of a law, a veto override, a motion to
  reject a bill) and on confidence; at least MIN_SIDE votes outside the biggest camp (abstentions count: they are
  an answer too), one per bill (the decision: the whole or the veto before a rejection, the latest when repeated).
- Amendments fill the set up to TARGET: every contested one whose text is published (minority motions and the
  Senate's included) is weighed by Sonnet (0 technical - 3 major) without being shown the votes or who proposed it,
  and the code picks by weight, spreading the questions over the bills (PER_BILL) and over votes that split the
  clubs differently, one of each group changing the same thing. Weight 0 is never asked, so a thin sitting may
  stay under MIN_QUESTIONS. The Sejm votes on rejecting a Senate amendment: those ballots are flipped.
- A vote already in the main set keeps its question there. Sonnet words each question ("Tak" = for the law or the
  amendment), a short label and an explanation (what "Tak" means); a second pass checks each against the source
  text, a wrong one is written again once and then left out, and the next amendments in line take its place.
- A set already published (data/kompas_sittings/<N>.json) keeps its questions and their places, since links number
  them by place; new ones come after.
- Stances (whole laws only; an amendment shows the clubs' votes without reasons, as the debates rarely give any),
  with the votes as the source of truth: each club's position and counts come from the ballots (clubs as
  now, as on the Kompas page). Up to SPEECHES_PER_CLUB speeches per club on the bill (this sitting and the EARLIER
  ones before it) are classified (for / against / mixed / none, a word-for-word quote); a quote is offered only if
  its MP voted as their club did and the speech points the same way. Sonnet writes the reasons; a second pass checks
  every reason against the position, and those flagged are dropped (a club left without one gets a reason from its
  vote alone, marked "(wnioskowane)").
"""
import argparse
import html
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
from sejmomat.kompas import AMEND_TEXT_MAX, COHESION, FLIP, flipped  # noqa: E402

SITE = os.environ.get("SEJMOMAT_SITE", "https://sejmomat.pl")
OUT_DIR = ROOT / "data" / "kompas_sittings"
MODEL = os.environ.get("SEJMOMAT_AI_MODEL", "claude-sonnet-5-5")
MODEL_NAME = os.environ.get("SEJMOMAT_AI_MODEL_NAME", "Claude Sonnet 5.5")
CLAUDE = os.environ.get("CLAUDE_BIN", "claude")
MIN_SIDE = 30            # votes outside the biggest camp for a vote to be a question
TARGET = 30              # questions in a set: the laws, then amendments up to this many
MIN_QUESTIONS = 20       # under this many, PER_BILL and the one-of-a-group rule are dropped
PER_BILL = 10            # amendments asked per bill
REFILLS = 2              # times the questions left out by the check are replaced by other amendments
AMEND_CHARS = 3000       # of an amendment's text sent to the model
REASONS_CHARS = 5000     # of a bill's own justification, for a bill with no AI summary
SPEECHES_PER_CLUB = 3    # speeches classified per club and bill (the longest)
EARLIER = 2              # sittings before this one whose debate on the bill counts
MAX_CHARS = 6000         # of one speech sent to the classifier (opening and close kept)
TIMEOUT = 900
WORKERS = int(os.environ.get("SEJMOMAT_AI_WORKERS", "4"))   # `claude -p` at once (the bot on the VPS: 2)
KINDS = {"final": 0, "veto": 0, "confidence": 0, "no_confidence": 0, "reject_bill": 1}   # priority within a bill: the decision before a rejection motion
KIND_WORDS = {"final": "głosowanie nad całością projektu", "veto": "głosowanie nad odrzuceniem weta Prezydenta (za = ustawa mimo weta)",
              "reject_bill": "głosowanie nad wnioskiem o odrzucenie projektu (za = odrzucić projekt)",
              "confidence": "głosowanie nad wotum zaufania (Tak = za wotum zaufania)",
              "no_confidence": "głosowanie nad wotum nieufności (Tak = za odwołaniem)",
              "amendment": "głosowanie nad poprawką (Tak = za poprawką)"}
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

def vid(v):
    return f"{v['sitting']}-{v['votingNumber']}"


def kind_of(v):
    if v.get("amendments"):
        return "amendment"
    m = v.get("motion")
    return m[0] if isinstance(m, list) and m else m


def contested(v):
    t = v.get("totals") or {}
    sides = sorted(t.get(k, 0) for k in CODE)
    return sides[0] + sides[1] >= MIN_SIDE


def full(v):
    """The vote with its ballots and amendments' texts; "senate" set as the build has it (flipped() needs it)."""
    v = get(f"api/v1/votes/{v['sitting']}/{v['votingNumber']}.json")
    v["senate"] = any(a["kind"] == "senate" for a in v.get("amendments") or [])
    return v


def choose_laws(votes, skip_bills=()):
    """The contested whole-law and confidence votes, in the order they were taken."""
    best = {}
    for v in votes:
        kind = kind_of(v)
        if kind not in KINDS or not contested(v):
            continue
        title = v.get("title") or ""
        if kind == "final" and (not re.search(r"projek\w*\s+ustaw", title, re.I) or re.search(r"projek\w*\s+uchwał", title, re.I)):
            continue
        key = v.get("bill") or title
        rank = (KINDS[kind], -v["votingNumber"])   # the decision first, then the latest
        if key not in skip_bills and (key not in best or rank < best[key][0]):
            best[key] = (rank, v)
    return sorted((v for _, v in best.values()), key=lambda v: v["votingNumber"])


def amendment_text(v):
    """The text of every amendment voted on together, or "" when any of them has none."""
    texts = [(a.get("text") or "").strip() for a in v["amendments"]]
    return "\n\n".join(texts) if all(texts) else ""


def plain(markup):
    markup = re.sub(r"<del>(.*?)</del>", r"[skreślono: \1]", markup or "", flags=re.S)
    markup = re.sub(r"<ins>(.*?)</ins>", r"[dodano: \1]", markup, flags=re.S)
    return norm(html.unescape(re.sub(r"<[^>]+>", " ", markup)))


def compared(v):
    """The bill's provisions with the amendment's changes marked, as far as the site could match them."""
    rows = [f"{c['where']}: {plain(c.get('diffHtml'))}" for a in v["amendments"]
            for c in (a.get("billComparison") or {}).get("changes", []) if c.get("provisionFound")]
    return "\n".join(rows)[:AMEND_CHARS]


def signature(v):
    """How the clubs split: votes with the same signature tell the same clubs apart."""
    return tuple(sorted((c, x.get("line") or "-") for c, x in (v.get("clubs") or {}).items()))


def pick(cands, weights, room, least, taken=()):
    """Up to `room` of the amendment votes: the weightiest first, spread over bills and over the ways the clubs
    split. `least`: how many are wanted even if one bill or one group of like amendments has to give more.
    weights: {vote id: (weight, group)}. taken: amendments asked already, counted in the spread."""
    chosen, bills, splits = [], Counter(v["bill"] for v in taken), Counter(signature(v) for v in taken)
    groups = {(v["bill"], weights[vid(v)][1]) for v in taken}
    left = [v for v in cands if weights.get(vid(v), (0, ""))[0] > 0]
    for strict in (True, False):
        while left and len(chosen) < (room if strict else min(room, least)):
            def free(v):
                group = weights[vid(v)][1]
                return bills[v["bill"]] < PER_BILL and not (group and (v["bill"], group) in groups)
            pool = [v for v in left if free(v)] if strict else left
            if not pool:
                break
            v = min(pool, key=lambda v: (-weights[vid(v)][0], splits[signature(v)], bills[v["bill"]], v["votingNumber"]))
            left.remove(v)
            chosen.append(v)
            bills[v["bill"]] += 1
            splits[signature(v)] += 1
            groups.add((v["bill"], weights[vid(v)][1]))
    return chosen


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
Wstrzymuję się, a potem widzi, z którymi posłami i klubami głosowałby tak samo. Pytanie o ustawę dotyczy samej ustawy: "Tak" \
zawsze znaczy poparcie ustawy (także gdy w Sejmie głosowano wniosek o jej odrzucenie albo odrzucenie weta Prezydenta). \
Pytanie o poprawkę (pole "treść poprawki") dotyczy tylko tego, co zmienia poprawka, a nie całej ustawy: "Tak" zawsze znaczy \
poparcie poprawki, także poprawki Senatu. Przy wotum nieufności "Tak" = za odwołaniem, przy wotum zaufania "Tak" = za zaufaniem.

Pola:
- q: jedno pytanie zaczynające się od "Czy", prostym językiem, o tym, co ustawa realnie zmienia (np. "Czy obniżyć i uprościć \
składkę zdrowotną przedsiębiorców?"), nie tytuł ustawy. Najwyżej 160 znaków. Pytanie o poprawkę musi być zrozumiałe bez \
znajomości projektu: napisz, czego dotyczy ustawa i co poprawka zmieniłaby (np. "Czy strony pornograficzne powinny być \
blokowane w 24, a nie w 48 godzin od wpisu do rejestru?"). Przy budżecie: ile, komu zabrać i na co dać ("10 mln zł", nie \
"10.000 tys. zł"), z dopiskiem "(budżet na ROK r.)".
- short: krótka etykieta, 2–5 słów (np. "Niższa składka zdrowotna firm").
- explain: 2–4 zdania: co ustawa zmienia, co znaczy "Tak" (przy wniosku o odrzucenie: "Tak" = za dalszymi pracami nad \
projektem; przy wecie: "Tak" = ustawa mimo weta), czym uzasadniają ją autorzy. Przy poprawce: co przewiduje projekt, co \
zmienia poprawka i co znaczy "Tak"; uzasadnienia autorów nie zgaduj. Bez wyniku głosowania, bez ocen, bez nazw klubów.
Pisz tylko to, co wynika z podanego materiału. Jeśli jest pole "uwaga do poprzedniej wersji", popraw wskazany błąd.
Neutralnie, bez długich myślników (—). Odpowiadasz wyłącznie obiektem JSON z listą "items", z tym samym "id"."""
Q_SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
    "id": {"type": "string"}, "q": {"type": "string"}, "short": {"type": "string"}, "explain": {"type": "string"}},
    "required": ["id", "q", "short", "explain"]}}}, "required": ["items"]}


def justification(bill):
    """The opening of the authors' own justification, from the bill's print."""
    path = ROOT / "data" / "prints" / f"{bill}.txt"
    text = path.read_text(encoding="utf-8") if bill and path.exists() else ""
    m = re.search(r"^\s*U\s*Z\s*A\s*S\s*A\s*D\s*N\s*I\s*E\s*N\s*I\s*E\b", text, re.M | re.I)
    return norm(text[m.end():m.end() + 2 * REASONS_CHARS])[:REASONS_CHARS] if m else ""


def source(v, bills):
    """What the model is told about a vote."""
    ai = bills.get(v.get("bill")) or {}
    out = {"id": vid(v), "tytuł": v.get("agenda") or v.get("title"), "głosowanie": KIND_WORDS[kind_of(v)],
           "streszczenie projektu (AI)": ai.get("summary"), "najważniejsze zmiany": ai.get("points")}
    if not ai.get("summary"):
        out["z uzasadnienia projektu"] = justification(v.get("bill"))
    if v.get("amendments"):
        out["autor poprawki"] = "Senat" if v["senate"] else "posłowie"
        out["treść poprawki"] = amendment_text(v)[:AMEND_CHARS]
        out["przepisy projektu ze zmianami"] = compared(v)
    return {k: x for k, x in out.items() if x}


C_SYSTEM = """Sprawdzasz pytania do Kompasu sejmowego z materiałem źródłowym. "Tak" ma zawsze znaczyć poparcie ustawy albo \
poprawki (także gdy w Sejmie głosowano jej odrzucenie). Wskaż pytanie (pola "pytanie" i "wyjaśnienie"), które: odwraca sens \
zmiany, podaje kwotę, termin lub fakt niezgodny z materiałem, pyta o całą ustawę zamiast o poprawkę, dopisuje coś, czego w \
materiale nie ma, nie pozwala zrozumieć, co się zmieni, albo dotyczy poprawki czysto redakcyjnej (te same zasady zapisane \
inaczej), o której czytelnik nie może mieć zdania. Nie oceniaj stylu. Jeśli wszystko pasuje, zwróć pustą listę."""
C_SCHEMA = {"type": "object", "properties": {"flags": {"type": "array", "items": {"type": "object", "properties": {
    "id": {"type": "string"}, "note": {"type": "string"}}, "required": ["id", "note"]}}}, "required": ["flags"]}


def word_questions(votes, bills, log=print):
    """{vote id: {q, short, explain}}; a question the check still finds wrong when written again is left out."""
    src = {vid(v): source(v, bills) for v in votes}

    def write(batch):
        got = claude(Q_SYSTEM, Q_SCHEMA, json.dumps(batch, ensure_ascii=False))
        return {it["id"]: {"q": tidy(it["q"]), "short": tidy(it["short"]), "explain": tidy(it["explain"])} for it in got["items"]}

    def check(batch):
        return claude(C_SYSTEM, C_SCHEMA, json.dumps(batch, ensure_ascii=False))["flags"]

    def round_(items):
        with ThreadPoolExecutor(WORKERS) as pool:
            got = {k: q for b in pool.map(write, batches(items, 8)) for k, q in b.items() if k in src}
            flags = {f["id"]: f["note"] for b in pool.map(check, batches(
                [{**src[k], "pytanie": q["q"], "wyjaśnienie": q["explain"]} for k, q in got.items()], 8)) for f in b if f["id"] in got}
        return got, flags

    out, flags = round_(list(src.values()))
    again = [k for k in src if k in flags or k not in out]
    if again:
        log(f"{len(again)} questions written again: " + "; ".join(f"{k}: {flags.get(k, 'missing')}" for k in again))
        fixed, still = round_([{**src[k], "uwaga do poprzedniej wersji": flags.get(k, "")} for k in again])
        for k in again:
            out.pop(k, None)
            if k in fixed and k not in still:
                out[k] = fixed[k]
            else:
                log(f"left out: {k} ({still.get(k, 'missing')})")
    return out


# --- amendments: which are worth asking about

A_SYSTEM = """Wybierasz poprawki do Kompasu sejmowego: quizu, w którym czytelnik odpowiada Tak / Nie na pytania z głosowań. \
Dla każdej poprawki podaj "weight":
0 = techniczna, redakcyjna, porządkowa (słownictwo, odesłania, numeracja, przepisy przejściowe, sam termin wejścia w życie bez \
większego znaczenia) albo niezrozumiała z podanego tekstu;
1 = realna, ale drobna lub bardzo specjalistyczna zmiana;
2 = wyraźna zmiana zasad, praw, obowiązków, kar albo pieniędzy, o której zwykły czytelnik może mieć zdanie;
3 = ważna zmiana: spór o wartości, prawa obywateli, prywatność, duże pieniądze albo instytucje państwa.
Oceniasz samą treść, neutralnie. "group": krótka etykieta, identyczna dla poprawek do tego samego projektu, które zmieniają \
to samo w podobny sposób (np. dwie definicje tego samego pojęcia); inaczej pusty napis. Zwróć każdy "id" z listy.
Odpowiadasz wyłącznie obiektem JSON z listą "items"."""
A_SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
    "id": {"type": "string"}, "weight": {"type": "integer", "minimum": 0, "maximum": 3}, "group": {"type": "string"}},
    "required": ["id", "weight", "group"]}}}, "required": ["items"]}


def weigh(votes):
    """{vote id: (weight, group)}; a bill's amendments go together (in batches of 40), so that groups hold."""
    by_bill = defaultdict(list)
    for v in votes:
        by_bill[v["bill"]].append({"id": vid(v), "projekt": v.get("agenda") or v.get("title"), "treść": amendment_text(v)[:1200],
                                   "przepisy projektu ze zmianami": compared(v)[:800]})
    jobs = [b for items in by_bill.values() for b in batches(items, 40)]
    with ThreadPoolExecutor(WORKERS) as pool:
        got = pool.map(lambda b: claude(A_SYSTEM, A_SCHEMA, json.dumps(b, ensure_ascii=False))["items"], jobs)
        return {it["id"]: (it["weight"], norm(it["group"]).lower()) for b in got for it in b}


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
    return [{"id": f"{mp}:{vid(vote)}", "mp": mp, "vid": vid(vote), "text": text, "title": vote.get("agenda") or vote.get("title"),
             "kind": kind_of(vote)}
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

def published(sitting):
    path = OUT_DIR / f"{sitting}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def proposer(v, kompas):
    """The amendment's author as the page names it, or None (the page names the Senate itself)."""
    names = {c["id"]: c["name"] for c in kompas["clubs"]}
    clubs = [] if v["senate"] else (v.get("proposer") or {}).get("clubs") or []
    return ", ".join(names[c] for c in clubs) if clubs and all(c in names for c in clubs) else None


def in_order(laws, amendments):
    """A bill's law, then its amendments; the bills in the order the Sejm voted on them."""
    first = {}
    for v in sorted(laws + amendments, key=lambda v: v["votingNumber"]):
        first.setdefault(v.get("bill") or v["title"], v["votingNumber"])
    return sorted(laws + amendments, key=lambda v: (first[v.get("bill") or v["title"]], bool(v.get("amendments")), v["votingNumber"]))


def make(sitting, log=print):
    kompas = get("dane/kompas.json")
    main_q = {q["id"]: q for q in kompas["questions"] if q.get("tier") in range(1, 10)}   # not another sitting's
    bills = json.loads((ROOT / "data" / "ai" / "bills.json").read_text(encoding="utf-8"))
    old = published(sitting)
    kept = {q["id"] for q in old.get("questions", [])}
    votes = get(f"api/v1/sittings/{sitting}.json")
    laws = choose_laws(votes, {v["bill"] for v in votes if vid(v) in kept and v.get("bill") and not v.get("amendments")})
    with ThreadPoolExecutor(WORKERS) as pool:
        laws = list(pool.map(full, laws))
        cands = [v for v in pool.map(full, [v for v in votes if v.get("amendments") and contested(v) and vid(v) not in kept])
                 if amendment_text(v)]
    log(f"sitting {sitting}: {len(kept)} questions kept, {len(laws)} laws, {len(cands)} contested amendments with a text")
    have = len(kept) + len(laws)
    amendments, weights = [], {}
    if cands and have < TARGET:
        weights = weigh(cands)
        log("weights: " + ", ".join(f"{w}: {n}" for w, n in sorted(Counter(w for w, _ in weights.values()).items(), reverse=True)))
        amendments = pick(cands, weights, TARGET - have, MIN_QUESTIONS - have)
    if not laws and not amendments:
        return old or {"sitting": sitting, "questions": [], "stances": {}}
    worded, todo = {}, laws + amendments
    for turn in range(REFILLS + 1):
        new = [v for v in todo if vid(v) not in main_q]
        worded.update(word_questions(new, bills, log) if new else {})
        tried = {vid(v) for v in amendments}
        good = [v for v in amendments if vid(v) in worded or vid(v) in main_q]
        todo = pick([v for v in cands if vid(v) not in tried], weights, TARGET - have - len(good), MIN_QUESTIONS - have - len(good), good)
        if not todo or turn == REFILLS:
            break
        amendments += todo
    votes = in_order(laws, amendments)
    mps = {m["i"] for m in kompas["mps"]}
    questions, items = [], []
    for v in votes:
        q = worded.get(vid(v)) or ({k: main_q[vid(v)].get(k) for k in ("q", "short", "explain")} if vid(v) in main_q else None)
        if not q:
            continue
        if v.get("amendments"):
            # the amendment's own words, shown under the question as in the "dla bezrobotnych" set
            text = amendment_text(v)
            text = norm(text) if len(norm(text)) <= AMEND_TEXT_MAX else norm(text)[:AMEND_TEXT_MAX].rsplit(" ", 1)[0] + "…"
            questions.append({"id": vid(v), **q, "by": proposer(v, kompas), "text": text})
            continue
        questions.append({"id": vid(v), **q})
        pos = positions(v, mps)
        items.append({"id": vid(v), "vote": v, "q": q["q"], "flip": flipped(v), "outcome": v.get("outcome") or (v.get("result") or {}).get("label", ""),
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
    why, flagged = reasons(items) if items else ({}, 0)
    log(f"{flagged} reasons dropped by the check")
    dates = sorted({v["date"][:10] for v in votes} | set(old.get("dates") or []))
    return {"sitting": sitting, "dates": dates, "model": MODEL_NAME, "date": date.today().isoformat(),
            "questions": old.get("questions", []) + questions, "stances": {**(old.get("stances") or {}), **why},
            "_about": "Kompas: zestaw pytań z jednego posiedzenia (tools/kompas_sitting.py). Pytania i wyjaśnienia napisał model "
                      "językowy; stanowiska klubów i liczby głosów wynikają z głosowań, powody sprawdzone drugim przebiegiem."}


def preview(doc):
    lines = [f"# Kompas: posiedzenie {doc['sitting']} ({len(doc['questions'])} pytań)", ""]
    for q in doc["questions"]:
        about = f" · poprawka{': ' + q['by'] if q.get('by') else ''}" if q.get("text") else ""
        lines += [f"## {q['short']}  ({q['id']}{about})", f"**{q['q']}**", "", q.get("explain") or "", ""]
        if q.get("text"):
            lines += [f"> {q['text']}", ""]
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
