# The sample of the Sejm's data

`data/` here holds a few sittings of the Sejm's data in the layout of the repository's `data/`, made by
`python tools/sample_data.py` (docs/dane.md, B 4): sittings 71 and 72 whole, with their transcripts, the prints and
processes they name, the committee meetings and questions of their dates; the votes the Kompas asks about from
other sittings; the MPs, clubs, committees, earlier terms, RCL numbers and consultations whole. Texts over 300,000
characters are left out (their records stay).

Tests that need the Sejm's data read it from here (`SAMPLE` in `tests/conftest.py`; `SEJMOMAT_DATA` names another
folder, e.g. `SEJMOMAT_DATA=data` for the whole term). The pull requests' build uses it too:

    SEJMOMAT_DATA=tests/sample/data python -m sejmomat build

Made again when something the build needs is missing from it, never by hand.
