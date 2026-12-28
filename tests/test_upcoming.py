"""The upcoming sitting's page: the hour the sitting begins and the agenda by the days of the Chancellery's timetable."""
from sejmomat import agenda, build

HTML = """<div style="text-align:center;"><strong>Początek obrad 13 stycznia 2027 r. o godz. 10:00</strong></div>
<ol><li value="1"><div><strong>Pierwsze czytanie</strong> rządowego projektu ustawy (druk nr 3446)</div></li></ol>"""


def test_the_hour_the_sitting_begins_is_read_from_the_heading():
    assert agenda.parse(HTML)["start"] == "10:00"
    assert agenda.parse("<ol><li value=\"1\"><div><strong>Wybór</strong> sędziego</div></li></ol>")["start"] is None
    assert agenda.parse(HTML.replace("o godz. 10:00", "o godz. 9.30"))["start"] == "9:30"


def _upcoming():
    items = [{"n": str(n), "kind": "Pierwsze czytanie", "rest": f"projekt {n}"} for n in range(1, 5)]
    return {"groups": [{"items": items}, {"items": [{"n": "1", "kind": "Sprawozdanie", "rest": "dodatkowe"}]}]}


def test_no_days_until_the_timetable_is_out():
    assert build._day_plan(_upcoming(), []) == ([], [])


def test_items_go_to_the_day_and_hour_of_their_slot_and_the_rest_stays_unplanned():
    slots = [("2027-01-13", [{"from": "10:00", "to": "11:30", "points": [1]}, {"from": "11:30", "to": "13:00", "points": [2, 9]}]),
             ("2027-01-14", [{"from": "09:00", "to": "10:00", "points": [3]}, {"from": "15:00", "to": "16:00", "points": [3]}])]
    days, unplanned = build._day_plan(_upcoming(), slots)
    assert [d["day"] for d in days] == ["2027-01-13", "2027-01-14"]
    assert [d["from"] for d in days] == ["10:00", "09:00"]
    assert [r["item"]["n"] for r in days[0]["items"]] == ["1", "2"]            # point 9 is on no list of the agenda
    assert days[1]["items"][0]["slots"] == [("09:00", "10:00"), ("15:00", "16:00")]
    assert [i["n"] for i in unplanned] == ["4"]                                  # the later list is never matched to a slot
