"""The 41 constituencies as shapes, into data/geo/okregi.json: an SVG path per constituency and per powiat (and city with
powiat rights), with a point for its label, for the maps on okregi.html, the constituency pages and MP pages
(sejmomat/geo.py draws them).

    python tools/geo.py fetch    # GUGiK's powiat boundaries into cache/geo/ (about 100 MB of GML, a few minutes)
    python tools/geo.py build    # data/geo/okregi.json from them (needs Node for mapshaper, through npx)
    python tools/geo.py fit      # only the projection of an existing data/geo/okregi.json (380 small requests)

The boundaries are GUGiK's register of boundaries (Państwowy Rejestr Granic, layer A02_Granice_powiatow, from its
WFS service), free to reuse under the Geodetic and Cartographic Law; the site credits "Źródło: GUGiK". They come in
Poland's own projection (PUWG 1992, EPSG:2180, metres), which is used as it is. A constituency is the union of its
powiats and cities, as data/districts.json lists them (from the Electoral Code's annex): a powiat is matched by its
name within the constituency's voivodeship (the first two digits of its TERYT code), and the build stops if any of
the 380 is matched to no constituency or to two. mapshaper simplifies the powiats with their shared borders kept
exact, then joins them into constituencies, so the two layers fit each other. Redo it if the constituencies are
redrawn or the powiats change.

The file also keeps the projection from PUWG 1992 to the map's units ("projection": x = scale * (easting - x0),
y = scale * (-northing - y0)), so a point from the reader's location can be placed on the map (static/district.js).
`fit` finds it for a file made before it was kept: each powiat's envelope from the WFS (one request a powiat, the
outline left out) against its bounding box on the map, by least squares; off by about 0.2 of a unit (150 m).
"""
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache" / "geo"
OUT = ROOT / "data" / "geo" / "okregi.json"
WFS = ("https://mapy.geoportal.gov.pl/wss/service/PZGIK/PRG/WFS/AdministrativeBoundaries?SERVICE=WFS&VERSION=2.0.0"
       "&REQUEST=GetFeature&TYPENAMES=ms:A02_Granice_powiatow&COUNT=40&STARTINDEX={}")
NS = {"gml": "http://www.opengis.net/gml/3.2", "ms": "http://mapserver.gis.umn.edu/mapserver",
      "wfs": "http://www.opengis.net/wfs/2.0"}
MAPSHAPER = "mapshaper@0.6"
# Share of the points kept (Visvalingam): little for the map of the whole country, more for a constituency drawn
# large with its powiats
SIMPLIFY = {"country": "0.35%", "zoom": "1.5%"}
WIDTH = 1000           # the map's width in SVG units; the height follows Poland's shape

# TERYT codes of the voivodeships (the first two digits of a powiat's code)
VOIVODESHIPS = {"02": "dolnośląskie", "04": "kujawsko-pomorskie", "06": "lubelskie", "08": "lubuskie", "10": "łódzkie",
                "12": "małopolskie", "14": "mazowieckie", "16": "opolskie", "18": "podkarpackie", "20": "podlaskie",
                "22": "pomorskie", "24": "śląskie", "26": "świętokrzyskie", "28": "warmińsko-mazurskie",
                "30": "wielkopolskie", "32": "zachodniopomorskie"}


def fetch():
    """Every powiat, 40 to a request, into cache/geo/powiaty-NNNN.xml."""
    CACHE.mkdir(parents=True, exist_ok=True)
    start = 0
    while True:
        for attempt in range(3):
            try:
                with urllib.request.urlopen(WFS.format(start), timeout=300) as r:
                    xml = r.read()
                break
            except OSError as e:
                print(f"retrying {start}: {e}")
                time.sleep(10)
        else:
            sys.exit(f"could not fetch the powiats from {start}")
        n = int(re.search(rb'numberReturned="(\d+)"', xml)[1])
        if not n:
            break
        (CACHE / f"powiaty-{start:04d}.xml").write_bytes(xml)
        start += n
        print(f"{start} powiats")


def _ring(el):
    nums = [float(x) for x in el.find(".//gml:posList", NS).text.split()]
    # EPSG:2180's axes are northing, easting: SVG wants x east, y down
    return [[nums[i + 1], -nums[i]] for i in range(0, len(nums), 2)]


def read_powiats():
    """GeoJSON features from the cached GML: {"teryt", "name"} and the outline."""
    features = []
    for path in sorted(CACHE.glob("powiaty-*.xml")):
        for member in ET.parse(path).getroot().iterfind("wfs:member", NS):
            unit = member[0]
            teryt, name = unit.findtext("ms:JPT_KOD_JE", namespaces=NS), unit.findtext("ms:JPT_NAZWA_", namespaces=NS)
            polygons = [[_ring(p.find("gml:exterior", NS))] + [_ring(i) for i in p.iterfind("gml:interior", NS)]
                        for p in unit.iter(f"{{{NS['gml']}}}Polygon")]
            features.append({"type": "Feature", "properties": {"teryt": teryt, "name": name},
                             "geometry": {"type": "MultiPolygon", "coordinates": polygons}})
    return features


def _plain(name):
    return re.sub(r"^(powiat|miasto)\s+", "", name.strip(), flags=re.I).lower()


def assign(features):
    """Each powiat's constituency, from data/districts.json; stops on any powiat matched to none or to two."""
    districts = json.loads((ROOT / "data" / "districts.json").read_text(encoding="utf-8"))
    voiv_of = {}
    for m in json.loads((ROOT / "data" / "mps.json").read_text(encoding="utf-8")):
        if m.get("districtNum") and m.get("voivodeship"):
            voiv_of[str(m["districtNum"])] = m["voivodeship"]
    want = {}   # (voivodeship, name) -> [district]
    for num, d in districts.items():
        for name in d["powiats"] + d["cities"]:
            want.setdefault((voiv_of[num], name.lower()), []).append(int(num))
    problems, used = [], set()
    for f in features:
        p = f["properties"]
        key = (VOIVODESHIPS[p["teryt"][:2]], _plain(p["name"]))
        nums = want.get(key, [])
        if len(nums) != 1:
            problems.append(f"{p['teryt']} {p['name']}: {nums or 'no constituency'}")
            continue
        p["district"] = nums[0]
        used.add(key)
    problems += [f"listed but not found: {k[1]} ({k[0]}), constituency {v}" for k, v in want.items() if k not in used]
    if problems:
        sys.exit("\n".join(["powiats not matched:"] + problems))
    return features


def simplify(features, keep):
    """mapshaper: the powiats simplified (keeping the share `keep` of their points) with shared borders kept, then
    joined into constituencies, a point inside each for its label, and the country's outline. Returns (powiats,
    constituencies, label points, country) as GeoJSON features."""
    with tempfile.TemporaryDirectory() as tmp:
        src, out = Path(tmp) / "powiaty.json", Path(tmp) / "out"
        src.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
        out.mkdir()
        subprocess.run(["npx", "-y", MAPSHAPER, "-i", str(src), "name=powiaty", "snap",
                        "-simplify", keep, "keep-shapes", "planar",
                        "-dissolve", "district", "+", "name=okregi",
                        "-points", "inner", "+", "name=etykiety",
                        "-dissolve", "target=powiaty", "+", "name=kraj",
                        "-o", str(out) + "/", "format=geojson", "target=*", "precision=1"], check=True)
        def read(name):
            doc = json.loads((out / f"{name}.json").read_text())
            # a layer with no fields (the country) comes as a GeometryCollection
            return doc.get("features") or [{"geometry": g, "properties": {}} for g in doc.get("geometries", [])]
        return read("powiaty"), read("okregi"), read("etykiety"), read("kraj")


def path_d(geometry, fit, digits):
    """An SVG path from a (Multi)Polygon in the map's units, rounded to `digits` decimals: the first point of a ring
    absolute, the rest as steps from the one before ("l"), points that round to the same place dropped."""
    polys = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    num = lambda v: f"{v:.{digits}f}".rstrip("0").rstrip(".") if digits else str(int(v))
    out = []
    for poly in polys:
        for ring in poly:
            pts = []
            for x, y in ring[:-1]:
                q = (round(fit(x, y)[0], digits), round(fit(x, y)[1], digits))
                if not pts or q != pts[-1]:
                    pts.append(q)
            if len(pts) < 3:
                continue
            steps = [f"{num(x - px)},{num(y - py)}".replace(",-", "-") for (px, py), (x, y) in zip(pts, pts[1:])]
            out.append(f"M{num(pts[0][0])},{num(pts[0][1])}l" + " ".join(steps).replace(" -", "-") + "z")
    return "".join(out)


def _outer_points(features):
    for f in features:
        g = f["geometry"]
        for poly in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]):
            yield from poly[0]


def build():
    features = assign(read_powiats())
    print(f"{len(features)} powiats, every one in a constituency")
    coarse = simplify(features, SIMPLIFY["country"])
    powiats, districts, labels, _ = simplify(features, SIMPLIFY["zoom"])
    xs, ys = zip(*_outer_points(districts))
    x0, y0, scale = min(xs), min(ys), WIDTH / (max(xs) - min(xs))
    fit = lambda x, y: ((x - x0) * scale, (y - y0) * scale)
    out = {
        "source": "GUGiK, Państwowy Rejestr Granic (A02_Granice_powiatow), " + date.today().isoformat(),
        "viewBox": [0, 0, WIDTH, round((max(ys) - y0) * scale)],
        # "d": the outline for the map of the whole country (whole units); "zoom": a finer one, drawn large with
        # the powiats of the same detail; "label": a point inside it; "bbox": [x0, y0, x1, y1]
        "country": path_d(coarse[3][0]["geometry"], fit, 0),   # Poland's outline, for the small maps
        "districts": {}, "powiats": {},
        "projection": {"crs": "EPSG:2180", "scale": scale, "x0": x0, "y0": y0},
    }
    label_at = {f["properties"]["district"]: [round(v) for v in fit(*f["geometry"]["coordinates"])] for f in labels}
    country = {f["properties"]["district"]: f["geometry"] for f in coarse[1]}
    for f in sorted(districts, key=lambda f: f["properties"]["district"]):
        n = f["properties"]["district"]
        xs, ys = zip(*(fit(x, y) for x, y in _outer_points([f])))
        out["districts"][str(n)] = {"d": path_d(country[n], fit, 0), "zoom": path_d(f["geometry"], fit, 1),
                                    "label": label_at[n], "bbox": [round(min(xs), 1), round(min(ys), 1),
                                                                   round(max(xs), 1), round(max(ys), 1)]}
    for f in sorted(powiats, key=lambda f: f["properties"]["teryt"]):
        p = f["properties"]
        out["powiats"][p["teryt"]] = {"name": p["name"], "district": p["district"], "d": path_d(f["geometry"], fit, 1)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    size = lambda key, rows: sum(len(r[key]) for r in rows.values()) // 1024
    print(f"wrote {OUT.relative_to(ROOT)}: {OUT.stat().st_size // 1024} KB (country map {size('d', out['districts'])} KB, "
          f"constituencies zoomed {size('zoom', out['districts'])} KB, powiats {size('d', out['powiats'])} KB)")


def _bbox(d):
    """[x0, y0, x1, y1] of an SVG path written by path_d."""
    xs, ys = [], []
    for ring in re.findall(r"M[^z]*z", d):
        nums = [float(n) for n in re.findall(r"-?[\d.]+", ring)]
        x, y = nums[0], nums[1]
        xs.append(x), ys.append(y)
        for i in range(2, len(nums) - 1, 2):
            x, y = x + nums[i], y + nums[i + 1]
            xs.append(x), ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)


def fit():
    """The projection of data/geo/okregi.json, found from the powiats' envelopes (see the module's notes)."""
    cache = CACHE / "envelopes.json"
    env = json.loads(cache.read_text()) if cache.exists() else {}
    url = (WFS.replace("COUNT=40", "COUNT=1") + "&PROPERTYNAME=ms:JPT_KOD_JE")
    start = len(env)
    while True:
        with urllib.request.urlopen(url.format(start), timeout=60) as r:
            xml = r.read().decode()
        if 'numberReturned="0"' in xml:
            break
        lo, hi = re.search(r"lowerCorner>([\d.]+) ([\d.]+)<", xml), re.search(r"upperCorner>([\d.]+) ([\d.]+)<", xml)
        env[re.search(r"JPT_KOD_JE>(\d+)<", xml)[1]] = [float(lo[1]), float(lo[2]), float(hi[1]), float(hi[2])]
        start += 1
    CACHE.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(env))
    out = json.loads(OUT.read_text(encoding="utf-8"))
    # the envelope is northing, easting; on the map x = scale * (easting - x0), y = scale * (-northing - y0)
    pairs = []
    for code, p in out["powiats"].items():
        b, (n0, e0, n1, e1) = _bbox(p["d"]), env[code]
        pairs += [(e0, b[0], 0), (e1, b[2], 0), (-n1, b[1], 1), (-n0, b[3], 1)]
    # one scale for both axes, an offset each: least squares on (source, map, axis)
    mean = [sum(src for src, _, ax in pairs if ax == a) / sum(1 for *_, ax in pairs if ax == a) for a in (0, 1)]
    mmap = [sum(m for _, m, ax in pairs if ax == a) / sum(1 for *_, ax in pairs if ax == a) for a in (0, 1)]
    num = sum((src - mean[ax]) * (m - mmap[ax]) for src, m, ax in pairs)
    den = sum((src - mean[ax]) ** 2 for src, _, ax in pairs)
    scale = num / den
    x0, y0 = (mean[a] - mmap[a] / scale for a in (0, 1))
    err = [abs(scale * (src - (x0, y0)[ax]) - m) for src, m, ax in pairs]
    print(f"scale {scale:.9f}, x0 {x0:.1f}, y0 {y0:.1f}; off by {sum(err) / len(err):.2f} on average, {max(err):.2f} at most")
    out["projection"] = {"crs": "EPSG:2180", "scale": round(scale, 12), "x0": round(x0, 1), "y0": round(y0, 1)}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    {"fetch": fetch, "build": build, "fit": fit}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: sys.exit(__doc__))()
