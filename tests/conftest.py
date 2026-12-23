"""What the tests share: SAMPLE, the folder of the Sejm's data the tests read (tests/sample/data, made by
tools/sample_data.py), or another that SEJMOMAT_DATA names (SEJMOMAT_DATA=data: the whole term)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = Path(os.environ.get("SEJMOMAT_DATA", "").strip() or ROOT / "tests" / "sample" / "data")
if not SAMPLE.is_absolute():
    SAMPLE = ROOT / SAMPLE
