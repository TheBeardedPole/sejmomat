"""Where a bill held up in the Sejm waits (sejmomat/pending.py)."""
from datetime import date

import pytest

from sejmomat import pending

IN, SENT = "Projekt wpłynął do Sejmu", "Skierowano do I czytania w komisjach"
POSITION, OPINION = "Wpłynęło stanowisko rządu", "Opinia organizacji samorządowej"


@pytest.mark.parametrize("names, place", [
    ([IN], ("referral", "marshal")), ([IN, OPINION], ("referral", "marshal")), ([IN, SENT], ("reading1_committee", "committee")),
    ([IN, SENT, POSITION], ("reading1_committee", "committee")), ([IN, POSITION, SENT, OPINION, POSITION], ("reading1_committee", "committee")),
    ([IN, SENT, "I czytanie w komisjach", POSITION], ("report", "committee"))])
def test_a_letter_does_not_move_a_bill(names, place):
    stages = [{"date": f"2026-0{i}-01", "name": n, "decision": "", "committee": "", "depth": 0} for i, n in enumerate(names, 1)]
    bill = {"number": "1", "title": "Poselski projekt", "type": "BILL", "submitted": "2026-01-01", "closed": None, "prints": [], "stages": stages}
    (b,) = pending.frozen({"1": bill}, {}, today=date(2026, 12, 20))["bills"]
    assert (b["place"], b["holder"]) == place and b["since"] == stages[-1]["date"]
