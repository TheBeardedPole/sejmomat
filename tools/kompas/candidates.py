"""Shortlist of votes for the compass (kompas.html), for the owner to pick from.

Ranks the term's contested votes (big clubs on opposite sides) and writes
tools/kompas/out/candidates.csv and candidates.md: one or two votes per bill,
topics kept varied, so the owner can choose and order the final 100
(mini = first 10, mid = 30, extended = 50, max = 100) in data/kompas.json.
Also writes out/picker.html: open it, sort votes into the four tiers, copy the JSON.

    python tools/kompas/candidates.py [--n 200]
"""
import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sejmomat.model import agenda_label, bill_key, print_meta  # noqa: E402
from sejmomat.stats import COALITION  # noqa: E402

DATA = ROOT / "data"
OUT = Path(__file__).parent / "out"

# Clubs whose line counts; small koła and niezrzeszeni do not decide "contested".
MAIN = ["KO", "PiS", "PSL-TD", "Polska2050-TD", "Polska2050", "Centrum", "Lewica",
        "Konfederacja", "Konfederacja_KP", "Razem"]
COHESION = 0.6   # share of a club's ballots for its line to count
# Procedural or personal votes: not questions about policy.
SKIP = re.compile(r"czas(ów)? debat|przerw|porządku dziennego|skład(u|zie)? (osobow|komisji)|"
                  r"wybór|wyboru|powołani|odwołani|wotum|uczczeni|upamiętn|rocznic|"
                  r"regulamin|uchylenie immunitetu|immunitet|kandydat|sprawozdani[ea] z działalności",
                  re.I)


def votes():
    for f in sorted(DATA.glob("votings/*.json"), key=lambda p: int(p.stem)):
        d = json.loads(f.read_text())
        for v in d["votings"]:
            if v.get("ballots"):
                v["sitting"] = d["sitting"]
                yield v


def line(ballots):
    n = {k: len(ballots.get(k, [])) for k in "YNA"}
    t = sum(n.values())
    if t < 3:
        return None
    k = max(n, key=n.get)
    return k if n[k] / t >= COHESION else "split"


def kind(v):
    t = f"{v.get('topic') or ''} {v.get('description') or ''}".lower()
    title = (v.get("title") or "").lower()
    if "weto" in title or "ponowne rozpatrzenie" in title:
        return "weto"
    if "senat" in title and "poprawk" in t:
        return "poprawka Senatu"
    if "senat" in title and "odrzuc" in t:
        return "odrzucenie przez Senat"
    if "odrzucenie" in t and "pierwszym czytaniu" in t:
        return "odrzucenie w 1. czytaniu"
    if "odrzucenie" in t:
        return "wniosek o odrzucenie"
    if "całoś" in t:
        return "całość"
    if "poprawk" in t or "wniosek mniejszości" in t or "wnioski mniejszości" in t:
        return "poprawka"
    if "odrzucenie" in t and "pierwszym czytaniu" in t:
        return "odrzucenie w 1. czytaniu"
    if "odrzucenie" in t:
        return "wniosek o odrzucenie"
    return "inne"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=200)
    args = ap.parse_args()

    tags = json.loads((DATA / "tags.json").read_text())
    ai = json.loads((DATA / "ai" / "bills.json").read_text())

    # How often each pair of main clubs takes the same line: a vote that splits
    # clubs that usually agree tells more about where a reader stands.
    same, both = Counter(), Counter()
    for v in votes():
        ls = {c: line(v["ballots"][c]) for c in MAIN if c in v["ballots"]}
        ls = {c: l for c, l in ls.items() if l in ("Y", "N")}
        for a in ls:
            for b in ls:
                if a < b:
                    both[a, b] += 1
                    same[a, b] += ls[a] == ls[b]
    agree = {k: same[k] / both[k] for k in both if both[k] >= 50}

    # Debate size: speeches citing any print of the bill, counted per root print.
    debate = Counter()
    for f in DATA.glob("speeches/*.json"):
        for st in json.loads(f.read_text()).get("statements", []):
            roots = {(print_meta(n) or {}).get("processPrint", [None])[0] for n in st.get("prints", [])}
            for r in roots - {None}:
                debate[str(r)] += 1

    rows = []
    for v in votes():
        k = kind(v)
        title = v.get("title") or ""
        if k == "inne" or SKIP.search(title) or SKIP.search(v.get("topic") or ""):
            continue
        if "ustaw" not in title.lower():   # resolutions are mostly declarations
            continue
        lines = {c: line(v["ballots"][c]) for c in MAIN if c in v["ballots"]}
        yes = [c for c, l in lines.items() if l == "Y"]
        no = [c for c, l in lines.items() if l == "N"]
        if not yes or not no:
            continue
        coal = {lines[c] for c in lines if c in COALITION and lines[c] in ("Y", "N")}
        cross = len(coal) > 1   # the coalition's clubs on opposite sides
        info = sum(agree.get(tuple(sorted((a, b))), 0) for a in yes for b in no)
        voted = v["yes"] + v["no"]
        margin = abs(v["yes"] - v["no"]) / voted if voted else 1
        root = bill_key(v)
        key = f"{v['sitting']}-{v['votingNumber']}"
        topics = tags["votes"].get(key) or tags["bills"].get(str(root), [])
        summary = (ai.get(str(root)) or {}).get("summary", "")
        score = (1 - margin) * 1.5 + 0.8 * info + (0.8 if cross else 0)
        score += {"całość": 1.0, "weto": 1.2, "odrzucenie w 1. czytaniu": 0.6,
                  "poprawka": 0.3, "poprawka Senatu": 0.2}.get(k, 0)
        score += 1.5 if summary else 0
        speeches = debate.get(str(root), 0)
        score += min(speeches, 120) / 60   # up to +2 for a long debate
        score += 0.3 if topics else 0
        rows.append({
            "id": key, "date": v["date"][:10], "root": root or "", "kind": k,
            "bill": agenda_label(title), "topic": v.get("topic") or "",
            "tags": "; ".join(topics), "za": " ".join(yes), "przeciw": " ".join(no),
            "split": " ".join(c for c, l in lines.items() if l == "split"),
            "yes": v["yes"], "no": v["no"], "abstain": v["abstain"],
            "passed": v["yes"] > v.get("majorityVotes", 0) or None,
            "cross": "tak" if cross else "", "info": round(info, 2), "speeches": speeches, "score": round(score, 2),
            "ai_summary": summary,
        })

    # At most two votes per bill (best first), then keep topics varied.
    by_bill = defaultdict(list)
    for r in sorted(rows, key=lambda r: -r["score"]):
        by_bill[r["root"] or r["bill"]].append(r)
    pool = []
    for group in by_bill.values():
        pool.extend(group[:1])
        rest = [r for r in group[1:] if r["kind"] != group[0]["kind"] or r["cross"] != group[0]["cross"]]
        pool.extend(rest[:1])
    pool.sort(key=lambda r: -r["score"])
    seen, picked = Counter(), []
    for r in pool:
        first = (r["tags"].split("; ") or [""])[0]
        if first and seen[first] >= 2:
            continue
        seen[first] += 1
        picked.append(r)
        if len(picked) >= args.n:
            break

    OUT.mkdir(exist_ok=True)
    fields = ["rank", "pick", "axis", *rows[0].keys()] if rows else []
    with open(OUT / "candidates.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fields)
        w.writeheader()
        for i, r in enumerate(picked, 1):
            w.writerow({"rank": i, "pick": "", "axis": "", **r})
    with open(OUT / "candidates.md", "w") as f:
        f.write(f"# Kompas: kandydaci ({len(picked)} z {len(rows)} spornych głosowań)\n\n")
        for i, r in enumerate(picked, 1):
            f.write(f"**{i}. [{r['id']}] {r['bill']}** ({r['date']}, {r['kind']}: {r['topic']})  \n"
                    f"Za: {r['za']} · Przeciw: {r['przeciw']}"
                    + (f" · Podzieleni: {r['split']}" if r['split'] else "")
                    + f" · {r['yes']}:{r['no']}:{r['abstain']}"
                    + (" · koalicja podzielona" if r["cross"] else "")
                    + (f"  \nTematy: {r['tags']}" if r["tags"] else "")
                    + (f"  \nAI: {r['ai_summary'][:300]}" if r["ai_summary"] else "") + "\n\n")
    data = [{"rank": i, **r} for i, r in enumerate(picked, 1)]
    tpl = (Path(__file__).parent / "picker_template.html").read_text()
    (OUT / "picker.html").write_text(tpl.replace("__DATA__", json.dumps(data, ensure_ascii=False)))
    print(f"{len(rows)} contested, {len(by_bill)} bills, wrote {len(picked)} to {OUT}")
    print("kinds:", Counter(r["kind"] for r in picked).most_common())
    print("cross-cutting:", sum(1 for r in picked if r["cross"]), "with AI summary:",
          sum(1 for r in picked if r["ai_summary"]))


if __name__ == "__main__":
    main()
