"""Test that .gitignore protects data files and no data files leak outside data/."""

from __future__ import annotations

from ofi_leadlag.config import REPO_ROOT

REQUIRED_PATTERNS = [
    "data/raw/",
    "data/interim/",
    "data/processed/",
    "*.csv",
    "*.csv.gz",
    "*.parquet",
    "*.npz",
]

ALLOWED_DATA_DIRS = {"data/raw", "data/interim", "data/processed"}
IGNORE_DIRS = {".venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".git", ".eggs", ".idea"}


def test_gitignore_contains_patterns() -> None:
    gitignore = (REPO_ROOT / ".gitignore").read_text()
    for pattern in REQUIRED_PATTERNS:
        assert pattern in gitignore, f".gitignore missing pattern: {pattern}"


def test_no_data_files_outside_allowed_dirs() -> None:
    """No *.csv, *.csv.gz, *.parquet, *.npz outside allowed dirs."""
    violations: list[str] = []

    for path in REPO_ROOT.rglob("*"):
        # Skip ignored directories
        parts = path.relative_to(REPO_ROOT).parts
        if any(p in IGNORE_DIRS for p in parts):
            continue

        if not path.is_file():
            continue

        # Check both .csv.gz (double suffix) and single suffix
        name = path.name
        rel = str(path.relative_to(REPO_ROOT))

        is_data_file = False
        if name.endswith(".csv.gz"):
            is_data_file = True
        elif path.suffix in {".csv", ".parquet", ".npz"}:
            is_data_file = True

        if is_data_file:
            in_allowed = any(rel.startswith(d + "/") for d in ALLOWED_DATA_DIRS)
            if not in_allowed:
                violations.append(rel)

    assert violations == [], f"Data files found outside allowed dirs: {violations}"
