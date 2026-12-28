"""The stylesheets' brackets close: a merge once lost the "}" of a phone's @media, and every section after it (the
amendments' list among them) applied on phones only."""
import re
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "static"


@pytest.mark.parametrize("name", sorted(p.name for p in STATIC.glob("*.css")))
def test_brackets_close(name):
    css = (STATIC / name).read_text(encoding="utf-8")
    css = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m[0]), css, flags=re.S)
    opened = []
    for m in re.finditer(r"[{}]", css):
        line = css.count("\n", 0, m.start()) + 1
        if m[0] == "{":
            opened.append(line)
        else:
            assert opened, f"{name}:{line}: a }} with nothing open"
            opened.pop()
    assert not opened, f"{name}: never closed, opened at lines {opened}"
