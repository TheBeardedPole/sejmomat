"""The sample of the Sejm's data (tests/sample, tools/sample_data.py): marked as one, and holding what the build
stops without."""
import json

from conftest import ROOT
from sejmomat import kompas, store


SAMPLE = ROOT / "tests" / "sample" / "data"


def test_marked_as_a_sample(monkeypatch):
    monkeypatch.setattr(store, "DATABASE", "")
    monkeypatch.setattr(store, "DATA", SAMPLE)
    assert store.is_sample()
    monkeypatch.setattr(store, "DATA", ROOT / "data")
    assert not store.is_sample()


def test_holds_the_kompas_main_questions():
    """A question of the main set without its vote is left out of a sample build: the set's sizes would change."""
    held = set()
    for f in (SAMPLE / "votings").glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        held |= {f"{d['sitting']}-{v['votingNumber']}" for v in d["votings"]}
    doc = kompas.load()
    missing = {q["id"] for q in doc["questions"]} - held
    assert not missing, f"remake the sample (python tools/sample_data.py): no votes {sorted(missing)}"
