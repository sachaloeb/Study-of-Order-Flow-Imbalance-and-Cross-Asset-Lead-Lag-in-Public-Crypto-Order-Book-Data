"""Structural verification of downloaded Tardis CSV files."""

from __future__ import annotations

import hashlib
import logging
from datetime import UTC
from pathlib import Path
from typing import Any

import pandas as pd

from ofi_leadlag import manifest as mf
from ofi_leadlag.config import REPO_ROOT, DataConfig

logger = logging.getLogger(__name__)

CHUNK_ROWS = 1_000_000

TRADES_COLUMNS = [
    "exchange", "symbol", "timestamp", "local_timestamp", "id", "side", "price", "amount",
]
QUOTES_COLUMNS = [
    "exchange", "symbol", "timestamp", "local_timestamp",
    "ask_amount", "ask_price", "bid_price", "bid_amount",
]
VALID_SIDES = {"buy", "sell", "unknown"}


def _hash_file(path: Path) -> str:
    """Compute SHA-256 of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(256 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _day_bounds_us(date_str: str) -> tuple[int, int]:
    """Return [start, end) microsecond timestamps for a UTC day."""
    from datetime import datetime
    d = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=UTC)
    start_us = int(d.timestamp() * 1_000_000)
    end_us = start_us + 86_400 * 1_000_000
    return start_us, end_us


def verify_file(
    file_path: Path,
    *,
    expected_exchange: str,
    expected_symbol: str,
    data_type: str,
    date: str,
    manifest_sha256: str | None = None,
) -> dict[str, Any]:
    """Verify a single file. Returns a checks dict with 'passed' bool and details."""
    checks: dict[str, Any] = {"passed": True, "fails": [], "reports": {}}
    expected_cols = TRADES_COLUMNS if data_type == "trades" else QUOTES_COLUMNS

    # Hash check
    on_disk_sha = _hash_file(file_path)
    if manifest_sha256 and on_disk_sha != manifest_sha256:
        checks["fails"].append(
            f"SHA-256 mismatch: manifest={manifest_sha256[:12]}... "
            f"disk={on_disk_sha[:12]}..."
        )
        checks["passed"] = False
        return checks

    day_start_us, day_end_us = _day_bounds_us(date)
    total_rows = 0
    nan_counts: dict[str, int] = {}
    ts_decrease_count = 0
    crossed_locked_count = 0
    non_positive_price_count = 0
    non_positive_amount_count = 0
    max_gap_us = 0
    first_ts: int | None = None
    last_ts: int | None = None
    prev_last_ts: int | None = None

    reader = pd.read_csv(
        file_path,
        compression="gzip",
        chunksize=CHUNK_ROWS,
        dtype=str,  # read as string first to check schema
    )

    chunk_num = 0
    for chunk in reader:
        chunk_num += 1

        # Header check (first chunk only)
        if chunk_num == 1:
            actual_cols = list(chunk.columns)
            if actual_cols != expected_cols:
                checks["fails"].append(
                    f"Header mismatch: expected {expected_cols}, "
                    f"got {actual_cols}"
                )
                checks["passed"] = False
                return checks

        rows = len(chunk)
        if rows == 0:
            continue
        total_rows += rows

        # exchange/symbol constant check
        if not (chunk["exchange"] == expected_exchange).all():
            checks["fails"].append("exchange column contains unexpected values")
            checks["passed"] = False
            return checks
        if not (chunk["symbol"] == expected_symbol).all():
            checks["fails"].append("symbol column contains unexpected values")
            checks["passed"] = False
            return checks

        # Parse local_timestamp as int64
        try:
            lt = pd.to_numeric(chunk["local_timestamp"], errors="raise").astype("int64")
        except (ValueError, TypeError):
            checks["fails"].append("Unparseable local_timestamp values")
            checks["passed"] = False
            return checks

        # Timestamp range check
        if (lt < day_start_us).any() or (lt >= day_end_us).any():
            checks["fails"].append(
                f"local_timestamp outside [{date}, {date}+1d): "
                f"min={lt.min()}, max={lt.max()}"
            )
            checks["passed"] = False
            return checks

        # First/last timestamps
        chunk_first = int(lt.iloc[0])
        chunk_last = int(lt.iloc[-1])
        if first_ts is None:
            first_ts = chunk_first
        last_ts = chunk_last

        # Timestamp decrease count (within chunk)
        diffs = lt.diff().iloc[1:]
        ts_decrease_count += int((diffs < 0).sum())

        # Cross-chunk gap
        if prev_last_ts is not None:
            gap = chunk_first - prev_last_ts
            if gap < 0:
                ts_decrease_count += 1
            max_gap_us = max(max_gap_us, abs(gap))

        # Max gap within chunk
        if len(diffs) > 0:
            max_gap_us = max(max_gap_us, int(diffs.abs().max()))

        prev_last_ts = chunk_last

        # Trades-specific: side check
        if data_type == "trades":
            invalid_sides = set(chunk["side"].dropna().unique()) - VALID_SIDES
            if invalid_sides:
                checks["fails"].append(f"Invalid side values: {invalid_sides}")
                checks["passed"] = False
                return checks

        # NaN counts
        for col in chunk.columns:
            nans = int(chunk[col].isna().sum() + (chunk[col] == "").sum())
            nan_counts[col] = nan_counts.get(col, 0) + nans

        # Quotes-specific reports
        if data_type == "quotes":
            # Crossed/locked quotes where both sides present
            ask_p = pd.to_numeric(chunk["ask_price"], errors="coerce")
            bid_p = pd.to_numeric(chunk["bid_price"], errors="coerce")
            both_present = ask_p.notna() & bid_p.notna()
            crossed_locked_count += int((bid_p[both_present] >= ask_p[both_present]).sum())

            # Non-positive prices
            non_positive_price_count += int((ask_p[ask_p.notna()] <= 0).sum())
            non_positive_price_count += int((bid_p[bid_p.notna()] <= 0).sum())

            # Non-positive amounts
            ask_a = pd.to_numeric(chunk["ask_amount"], errors="coerce")
            bid_a = pd.to_numeric(chunk["bid_amount"], errors="coerce")
            non_positive_amount_count += int((ask_a[ask_a.notna()] <= 0).sum())
            non_positive_amount_count += int((bid_a[bid_a.notna()] <= 0).sum())

        if data_type == "trades":
            price = pd.to_numeric(chunk["price"], errors="coerce")
            amount = pd.to_numeric(chunk["amount"], errors="coerce")
            non_positive_price_count += int((price[price.notna()] <= 0).sum())
            non_positive_amount_count += int((amount[amount.notna()] <= 0).sum())

    # Zero rows check
    if total_rows == 0:
        checks["fails"].append("File has zero rows")
        checks["passed"] = False
        return checks

    # Populate reports
    checks["reports"] = {
        "row_count": total_rows,
        "first_local_timestamp": first_ts,
        "last_local_timestamp": last_ts,
        "ts_decrease_count": ts_decrease_count,
        "nan_counts": nan_counts,
        "crossed_locked_quotes": crossed_locked_count,
        "non_positive_prices": non_positive_price_count,
        "non_positive_amounts": non_positive_amount_count,
        "max_gap_s": max_gap_us / 1_000_000,
    }

    return checks


HASH_ONLY_ROLES = {"holdout_A_hash_only"}


def verify_hash_only(file_path: Path, *, manifest_sha256: str) -> dict[str, Any]:
    """For hash-only roles: re-hash and compare. Never parse contents."""
    checks: dict[str, Any] = {"passed": True, "fails": [], "reports": {}}
    on_disk_sha = _hash_file(file_path)
    if on_disk_sha != manifest_sha256:
        checks["fails"].append(
            f"SHA-256 mismatch: manifest={manifest_sha256[:12]}... "
            f"disk={on_disk_sha[:12]}..."
        )
        checks["passed"] = False
    return checks


def verify_all(cfg: DataConfig) -> bool:
    """Verify all files in the manifest. Returns True if all pass."""
    manifest_path = REPO_ROOT / cfg.manifest_path
    man = mf.load(manifest_path)
    all_passed = True

    for rel_path, entry in man.get("files", {}).items():
        file_path = REPO_ROOT / rel_path
        if not file_path.exists():
            logger.error("FAIL: %s not found on disk", rel_path)
            all_passed = False
            continue

        role = entry.get("role", "pilot")
        logger.info("Verifying %s (role=%s) ...", rel_path, role)

        if role in HASH_ONLY_ROLES:
            checks = verify_hash_only(
                file_path, manifest_sha256=entry["sha256"],
            )
        else:
            checks = verify_file(
                file_path,
                expected_exchange=entry["exchange"],
                expected_symbol=entry["symbol"],
                data_type=entry["data_type"],
                date=entry["date"],
                manifest_sha256=entry.get("sha256"),
            )

        # Update manifest with checks
        entry["checks"] = checks
        mf.save(man, manifest_path)

        if not checks["passed"]:
            for fail in checks["fails"]:
                logger.error("FAIL [%s]: %s", rel_path, fail)
            all_passed = False
        elif role in HASH_ONLY_ROLES:
            logger.info("  OK: hash verified (contents not parsed)")
        else:
            r = checks["reports"]
            logger.info(
                "  OK: %d rows, gap_max=%.3fs, ts_decreases=%d, "
                "crossed_locked=%d, nan=%s",
                r["row_count"],
                r["max_gap_s"],
                r["ts_decrease_count"],
                r["crossed_locked_quotes"],
                {k: v for k, v in r["nan_counts"].items() if v > 0} or "none",
            )

    return all_passed
