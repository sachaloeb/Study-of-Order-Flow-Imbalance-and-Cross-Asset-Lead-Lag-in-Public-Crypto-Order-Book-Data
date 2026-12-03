"""Tests for pre-registration test enumeration."""

from __future__ import annotations

import re

from ofi_leadlag.config import REPO_ROOT, StudyConfig
from ofi_leadlag.prereg import enumerate_tests


def test_enumerate_gives_27() -> None:
    cfg = StudyConfig.load()
    tests = enumerate_tests(cfg)
    assert len(tests) == 27


def test_prereg_md_matches_count() -> None:
    """The number in PREREGISTRATION.md must match enumerate_tests."""
    cfg = StudyConfig.load()
    tests = enumerate_tests(cfg)
    expected = len(tests)

    prereg_path = REPO_ROOT / "PREREGISTRATION.md"
    if not prereg_path.exists():
        return  # skip if file not yet created
    text = prereg_path.read_text()
    match = re.search(r"Total pre-registered tests:\s*(\d+)", text)
    assert match is not None, "PREREGISTRATION.md missing 'Total pre-registered tests: N'"
    actual = int(match.group(1))
    assert actual == expected, f"PREREGISTRATION.md says {actual}, enumerate_tests says {expected}"


def test_h3b_rows_are_holm() -> None:
    """H3b tests must have family = Holm."""
    cfg = StudyConfig.load()
    tests = enumerate_tests(cfg)
    h3b = [t for t in tests if t.hypothesis == "H3b"]
    assert len(h3b) == 2
    for t in h3b:
        assert t.family == "Holm"


def test_all_ids_unique() -> None:
    cfg = StudyConfig.load()
    tests = enumerate_tests(cfg)
    ids = [t.id for t in tests]
    assert len(ids) == len(set(ids))
