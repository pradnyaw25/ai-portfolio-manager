"""Every JSON file the site serves must parse in a browser, not just in Python.

Python's json module reads and writes the non-standard ``NaN`` and ``Infinity`` tokens;
``JSON.parse`` does not. ``public/decisions.html`` loads ``decisions.jsonl`` client-side,
and two rows carrying ``"end_price": NaN`` (2026-08-18, 2026-09-23) left the live trade
log on "Loading..." for three and a half months while every Python-side check passed.
``data/`` and ``public/`` are committed, so this test runs against the real files.
"""

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"
FILES = sorted(
    [*PUBLIC.glob("*.json"), *PUBLIC.glob("*.jsonl"), *PUBLIC.glob("*/*.jsonl"), ROOT / "data" / "decisions.jsonl"]
)


def _reject(constant: str):
    raise ValueError(f"non-standard JSON constant {constant!r}")


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_served_json_has_no_nan_or_infinity(path: Path):
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".jsonl":
        for n, line in enumerate(text.splitlines(), 1):
            if line.strip():
                try:
                    json.loads(line, parse_constant=_reject)
                except ValueError as e:
                    pytest.fail(f"{path.relative_to(ROOT)} line {n}: {e}")
    else:
        json.loads(text, parse_constant=_reject)
