"""sejmomat/votes.py: the vote rule, and the browser's copy of it (static/votes.js)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import SAMPLE
from sejmomat import votes

ROOT = Path(__file__).resolve().parent.parent
RULES = ("SIMPLE_MAJORITY", "ABSOLUTE_MAJORITY", "ABSOLUTE_STATUTORY_MAJORITY", "MAJORITY_THREE_FIFTHS", "STATUTORY_MAJORITY")


def vote(yes, no, abstain, kind, need=0):
    return {"yes": yes, "no": no, "abstain": abstain, "majorityType": kind, "majorityVotes": need}


def test_rules():
    assert votes.passed(vote(200, 199, 50, "SIMPLE_MAJORITY")) and not votes.passed(vote(200, 200, 0, "SIMPLE_MAJORITY"))
    # abstentions count against under an absolute majority (the Sejm's need: half of those voting, plus one)
    assert not votes.passed(vote(221, 174, 50, "ABSOLUTE_MAJORITY", 223))
    assert votes.passed(vote(221, 174, 18, "ABSOLUTE_MAJORITY", 207))
    # three fifths (a veto): at least the votes needed
    assert votes.passed(vote(264, 170, 0, "MAJORITY_THREE_FIFTHS", 261))
    assert not votes.passed(vote(250, 170, 0, "MAJORITY_THREE_FIFTHS", 252))   # more for than against is not enough
    assert votes.passed(vote(231, 0, 0, "STATUTORY_MAJORITY", 231)) and not votes.passed(vote(230, 0, 0, "STATUTORY_MAJORITY", 231))
    assert votes.surplus(vote(231, 0, 0, "STATUTORY_MAJORITY", 231)) == 0
    assert votes.surplus(vote(200, 200, 0, "SIMPLE_MAJORITY")) == -1


def test_margin_turns_where_the_result_does():
    for kind in RULES:
        for y in range(195, 235):
            for n, a in ((200, 0), (180, 30)):
                assert votes.passes(y, n, a, kind, 231) == (votes.margin(y, n, a, kind, 231) > 0)


def test_links():
    assert votes.slug({"sitting": 67, "votingNumber": 4}) == "67-4" and votes.slug((5, 12)) == "5-12"
    assert votes.url({"sitting": 67, "votingNumber": 4}, "../") == "../glosowanie/67-4.html"


def term_votes():
    out = []
    for f in sorted((SAMPLE / "votings").glob("*.json")):
        out += [{k: v.get(k) for k in ("yes", "no", "abstain", "majorityType", "majorityVotes")}
                for v in json.loads(f.read_text(encoding="utf-8"))["votings"]]
    return out


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_js_agrees_on_every_vote():
    cases = term_votes() + [vote(y, n, a, kind, 231) for kind in RULES for y in (229.5, 230, 231, 232)
                            for n, a in ((229, 1), (180, 50.5))]
    script = """
const V = require("./static/votes.js");
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
console.log(JSON.stringify({codes: V.CODES, api: V.API_CODE,
  got: cases.map((v) => [V.passed(v), V.margin(v.yes, v.no, v.abstain || 0, v.majorityType, v.majorityVotes || 0)])}));
"""
    run = subprocess.run(["node", "-e", script], cwd=ROOT, input=json.dumps(cases), capture_output=True, text=True, check=True)
    out = json.loads(run.stdout)
    assert out["codes"] == list(votes.CODES) and out["api"] == votes.API_CODE
    got = out["got"]
    want = [[votes.passed(v), votes.margin(v["yes"], v["no"], v["abstain"] or 0, v["majorityType"], v["majorityVotes"] or 0)]
            for v in cases]
    assert got == want
    assert len(cases) > 300   # the sample has 369 votes; SEJMOMAT_DATA=data, the whole term
