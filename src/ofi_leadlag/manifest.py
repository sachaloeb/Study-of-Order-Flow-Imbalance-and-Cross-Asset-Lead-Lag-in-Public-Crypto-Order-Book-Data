"""Atomic JSON manifest for downloaded files."""

from __future__ import annotations

import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1


def _now_utc() -> str:
    return datetime.now(UTC).isoformat()


def load(path: Path) -> dict[str, Any]:
    """Load an existing manifest or return empty structure."""
    if path.exists():
        return json.loads(path.read_text())
    return {"schema_version": SCHEMA_VERSION, "files": {}}


def save(manifest: dict[str, Any], path: Path) -> None:
    """Write manifest atomically with sorted keys."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_fd, tmp_path = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with open(tmp_fd, "w") as f:
            json.dump(manifest, f, indent=2, sort_keys=True)
            f.write("\n")
        Path(tmp_path).replace(path)
    except BaseException:
        Path(tmp_path).unlink(missing_ok=True)
        raise


def upsert_file(
    manifest: dict[str, Any],
    *,
    relative_path: str,
    url: str,
    exchange: str,
    data_type: str,
    symbol: str,
    date: str,
    size_bytes: int,
    sha256: str,
    md5_header: str | None,
    md5_computed: str,
    role: str = "pilot",
) -> None:
    """Add or update a file entry in the manifest."""
    manifest.setdefault("schema_version", SCHEMA_VERSION)
    manifest.setdefault("files", {})
    manifest["files"][relative_path] = {
        "url": url,
        "exchange": exchange,
        "data_type": data_type,
        "symbol": symbol,
        "date": date,
        "bytes": size_bytes,
        "sha256": sha256,
        "md5_header": md5_header,
        "md5_computed": md5_computed,
        "downloaded_at_utc": _now_utc(),
        "role": role,
        "checks": {},
    }
