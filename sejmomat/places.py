"""Towns by constituency, so a reader can find the MPs of a town that is not their
constituency's seat (Grudziądz is in no. 5, "Toruń"): data/districts.json, the cities with
powiat rights and the powiat seats of each constituency, read by tools/districts.py. The MP
list (templates/mps.html), the seating plan's search (dane/sala.json, static/home.js) and the
Kompas (dane/kompas.json, static/kompas.js) use it."""
import json

from .config import DATA
from .i18n import polish_key


def by_district():
    """{constituency number: [town, …]} sorted; {} without the file."""
    path = DATA / "districts.json"
    if not path.exists():
        return {}
    districts = json.loads(path.read_text(encoding="utf-8"))
    return {int(num): sorted(set(d.get("cities", [])) | set(d.get("seats", [])), key=polish_key) for num, d in districts.items()}


def population():
    """{town: inhabitants}: a search lists the bigger of the towns it finds first ("Opole" before
    Opole Lubelskie, "Nowy" Nowy Sącz, then Nowy Targ); {} without the file."""
    path = DATA / "districts.json"
    if not path.exists():
        return {}
    return {t: n for d in json.loads(path.read_text(encoding="utf-8")).values() for t, n in d.get("population", {}).items()}
