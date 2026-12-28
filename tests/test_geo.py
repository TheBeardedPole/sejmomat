"""The constituency shapes (data/geo/okregi.json, tools/geo.py) and the map's measures (sejmomat/geo.py)."""
import re

from sejmomat import geo

g = geo.load()


def test_every_constituency_has_a_shape():
    assert sorted(map(int, g["districts"])) == list(range(1, 42))
    w, h = g["viewBox"][2:]
    for n, d in g["districts"].items():
        assert re.fullmatch(r"(M[-\d.,]+l[-\d., ]+z)+", d["d"]), n
        assert d["zoom"].startswith("M")
        x0, y0, x1, y1 = d["bbox"]
        assert 0 <= x0 < x1 <= w + 1 and 0 <= y0 < y1 <= h + 1, n
        assert x0 <= d["label"][0] <= x1 and y0 <= d["label"][1] <= y1, n   # the label sits inside its box
    assert g["country"].startswith("M")


def test_powiats():
    # 314 powiats and 66 cities with powiat rights, each in one constituency
    assert len(g["powiats"]) == 380
    assert {p["district"] for p in g["powiats"].values()} == set(range(1, 42))
    toruń = {p["name"] for p in geo.powiats_of(5)}
    assert {"Toruń", "Grudziądz", "brodnicki"} <= toruń
    assert [p["city"] for p in geo.powiats_of(5)] == sorted(p["city"] for p in geo.powiats_of(5))   # cities last
    assert [(p["name"], p["city"]) for p in geo.powiats_of(19)] == [("Warszawa", True)]   # the city alone


def test_insets_inside_the_map():
    w, h = g["viewBox"][2:]
    for i in g["insets"]:
        assert 0 <= i["x"] and i["x"] + i["size"] <= w and 0 <= i["y"] and i["y"] + i["size"] <= h


def _districts():
    def d(num, seats, electorate, ballots, lists):
        return {"num": num, "seats": seats, "electorate": electorate, "turnout": ballots / electorate,
                "lists": [{"key": k, "name": k, "share": s} for k, s in lists]}
    return [d(1, 12, 800_000, 560_000, [("PiS", .35), ("KO", .3)]), d(2, 8, 600_000, 400_000, [("KO", .37)]),
            d(3, 20, 2_000_000, 1_700_000, [("KO", .43)])]


def test_layers():
    layers = {l["key"]: l for l in geo.layers(_districts())}
    assert list(layers) == ["lista", "frekwencja", "mandaty", "na-mandat"]
    assert layers["lista"]["fill"] == {1: "var(--c-PiS)", 2: "var(--c-KO)", 3: "var(--c-KO)"}
    assert [(k["name"], k["count"]) for k in layers["lista"]["legend"]] == [("KO", 2), ("PiS", 1)]
    seats = layers["mandaty"]
    assert seats["legend"][0]["low"] == 8 and seats["legend"][-1]["high"] == 20
    assert seats["fill"][2] == seats["legend"][0]["fill"] and seats["fill"][3] == seats["legend"][-1]["fill"]
    assert layers["na-mandat"]["value"] == {1: 66667, 2: 75000, 3: 100000}
    assert geo.layers([]) == []


def test_club_layer():
    dominant = {1: {"key": "KO", "name": "KO", "n": 5, "of": 12}, 2: {"key": "PiS", "name": "PiS", "n": 3, "of": 8},
                3: {"key": "KO", "name": "KO", "n": 9, "of": 20}}
    layers = {l["key"]: l for l in geo.layers(_districts(), dominant)}
    assert list(layers) == ["lista", "frekwencja", "mandaty", "na-mandat", "klub"]
    club = layers["klub"]
    assert club["fill"] == {1: "var(--c-KO)", 2: "var(--c-PiS)", 3: "var(--c-KO)"}
    assert [(k["name"], k["count"]) for k in club["legend"]] == [("KO", 2), ("PiS", 1)]
    assert all(l["short"] for l in layers.values())   # every measure has its button label


def test_quantile_steps():
    # one value far from the rest still leaves the others spread over the colours
    values = list(range(10)) + [1000]
    steps = geo._steps(values, quantiles=True)
    assert steps[0] == (0, 1) and steps[-1] == (9, 1000)
    assert sorted(v for lo, hi in steps for v in values if lo <= v <= hi) == values   # each value in one step
    assert geo._steps(values, quantiles=False)[0] == (0, 200)
