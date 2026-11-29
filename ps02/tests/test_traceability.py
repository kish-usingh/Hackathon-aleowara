"""The traceability table must only point at things that exist."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC = (ROOT / "docs" / "analysis" / "traceability.md").read_text(encoding="utf-8")


def test_every_referenced_test_exists():
    refs = set(re.findall(r"`(tests/[\w]+\.py)::([\w]+)`", DOC))
    assert len(refs) >= 40, "the table should reference many tests"
    missing = []
    for path, name in refs:
        src = (ROOT / path).read_text(encoding="utf-8") if (ROOT / path).exists() else ""
        if not re.search(rf"def {name}\b", src):
            missing.append(f"{path}::{name}")
    assert missing == [], missing


def test_every_referenced_source_file_exists():
    paths = set(re.findall(r"`((?:ripple|views)/[\w/]+\.py)`", DOC))
    assert paths and all((ROOT / p).exists() for p in paths), [p for p in paths if not (ROOT / p).exists()]


def test_the_open_items_are_stated_honestly():
    assert "**Open**" in DOC and "commit history" in DOC
