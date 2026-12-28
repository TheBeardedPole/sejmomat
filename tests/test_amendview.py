"""The amendment viewer's data (sejmomat/amendview.py) and the row alignment of an amendment's new text
(acts.split_units): lines that belong side by side must be rows of their own."""
import json

from sejmomat import acts, amendview

AMENDMENT = (
    "1) ukończyła w Rzeczypospolitej Polskiej: a) studia pierwszego stopnia na kierunku psychologia, albo "
    "b) jednolite studia magisterskie na kierunku psychologia i uzyskała tytuł zawodowy magistra na tym kierunku "
    "– przy czym kierunek psychologia prowadzony przez uczelnię posiada ocenę."
)


def test_list_items_joined_by_a_conjunction_are_rows_of_their_own():
    units = acts.split_units(AMENDMENT)
    assert [text.split(" ")[0] for _, text in units] == ["1)", "a)", "b)", "–"]
    assert [depth for depth, _ in units] == [0, 1, 1, 2]


def test_a_conjunction_inside_a_sentence_does_not_split():
    # "albo" before a word, and a label-like "a)" inside prose, stay in the row
    text = "1) posiada ocenę albo dyplom oraz inne dokumenty, w tym a) list"
    assert len(acts.split_units(text)) == 1


def _change(rows):
    return {"where": "art. 5", "art": "5", "rows": [{"depth": d, "state": s, "html": h} for d, s, h in rows],
            "up": [[0, "Art. 4. x"]], "down": []}


ROWS = [(0, "parent", "5. …"), (1, "same", "1) x"), (1, "changed", "a) <del>oraz</del><ins>i, albo</ins> y"),
        (1, "added", "b) nowy przepis tutaj"), (1, "removed", "c) stary")]


def test_counts_words_taken_out_and_put_in():
    assert amendview.counts(_change(ROWS)) == (1 + 2, 2 + 4, 1, 1)   # words: oraz + "c) stary"; "i, albo" + "b) nowy przepis tutaj"


def test_summary_names_the_kinds_and_the_size():
    s = amendview.summary([_change(ROWS)])
    assert s["kinds"] == ["words", "add", "repeal"]
    assert (s["out"], s["put"], s["count"]) == (3, 6, 1)
    assert s["scope"] in ("small", "medium", "large")


def test_change_data_keeps_the_rows_html_as_made():
    data = json.loads(amendview.change_data(_change(ROWS)))
    assert data["w"] == "art. 5" and data["a"] == "5"
    assert data["r"][2] == [1, "changed", "a) <del>oraz</del><ins>i, albo</ins> y"]
    assert data["u"] == [[0, "Art. 4. x"]]


def test_command_is_the_instruction_without_the_quoted_wording():
    assert amendview.command("w art. 5 w ust. 5 pkt 1 nadać brzmienie: „1) ukończyła…”") == "w art. 5 w ust. 5 pkt 1 nadać brzmienie:"
    assert len(amendview.command("w " + "słowo " * 80)) <= 160


class _Unit:
    def __init__(self, text):
        self.text = text

    def summary(self, limit=220):
        return self.text


def test_position_pins_the_articles_touched():
    articles = {str(n): _Unit(f"Art. {n}. x") for n in range(1, 11)}
    pos = amendview.position(articles, [{"art": "4"}, {"art": "9"}, {"art": "4"}, {"art": ""}])
    assert pos == {"total": 10, "pins": [4, 9], "art": "4"}
    assert amendview.position(articles, [{"art": ""}]) is None
    out = amendview.outline(articles, pos)
    assert [o[0] for o in out] == ["1", "2", "3", "4", "5", "6", "7"] and [o[2] for o in out].count(1) == 1
