"""Best-level OFI computation from Tardis quotes files.

OFI event definition follows Cont, Kukanov and Stoikov (2014).
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

QUOTES_COLUMNS = [
    "exchange", "symbol", "timestamp", "local_timestamp",
    "ask_amount", "ask_price", "bid_price", "bid_amount",
]

# Numeric columns to parse from string
_NUMERIC_COLS = ["ask_amount", "ask_price", "bid_price", "bid_amount"]

CHUNK_ROWS = 1_000_000


def _day_start_us(date_str: str) -> int:
    """Return microsecond timestamp for start of UTC day."""
    from datetime import UTC, datetime
    d = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=UTC)
    return int(d.timestamp() * 1_000_000)


def compute_ofi_events(
    lt: np.ndarray,
    bid_price: np.ndarray,
    bid_amount: np.ndarray,
    ask_price: np.ndarray,
    ask_amount: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Compute OFI event values for consecutive rows.

    Returns (timestamps[1:], ofi_events, skipped_count).
    Skips pairs where either side is NaN in row n or n-1.
    """
    n = len(lt)
    if n < 2:
        return np.array([], dtype=np.int64), np.array([], dtype=np.float64), 0

    # Previous and current
    pb_prev, pb_curr = bid_price[:-1], bid_price[1:]
    qb_prev, qb_curr = bid_amount[:-1], bid_amount[1:]
    pa_prev, pa_curr = ask_price[:-1], ask_price[1:]
    qa_prev, qa_curr = ask_amount[:-1], ask_amount[1:]

    # Valid mask: no NaN in either row for any of the four fields
    valid = (
        np.isfinite(pb_prev) & np.isfinite(pb_curr)
        & np.isfinite(qb_prev) & np.isfinite(qb_curr)
        & np.isfinite(pa_prev) & np.isfinite(pa_curr)
        & np.isfinite(qa_prev) & np.isfinite(qa_curr)
    )
    skipped = int((~valid).sum())

    # Bid side: 1[Pb_n >= Pb_{n-1}]*qb_n - 1[Pb_n <= Pb_{n-1}]*qb_{n-1}
    bid_term = (
        (pb_curr >= pb_prev).astype(np.float64) * qb_curr
        - (pb_curr <= pb_prev).astype(np.float64) * qb_prev
    )
    # Ask side: -1[Pa_n <= Pa_{n-1}]*qa_n + 1[Pa_n >= Pa_{n-1}]*qa_{n-1}
    ask_term = (
        -(pa_curr <= pa_prev).astype(np.float64) * qa_curr
        + (pa_curr >= pa_prev).astype(np.float64) * qa_prev
    )

    ofi = bid_term + ask_term
    ofi[~valid] = np.nan
    ts_out = lt[1:]

    return ts_out, ofi, skipped


def process_quotes_file(
    file_path: Path,
    date: str,
    interval_us: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict]:
    """Process a quotes file into per-interval OFI and dmid arrays.

    Returns (interval_starts_us, ofi_per_interval, dmid_per_interval, diagnostics).
    """
    day_start = _day_start_us(date)
    day_end = day_start + 86_400 * 1_000_000
    n_intervals = (day_end - day_start) // interval_us

    ofi_accum = np.zeros(n_intervals, dtype=np.float64)
    # For mid_end: last valid mid strictly before each interval boundary
    mid_end = np.full(n_intervals, np.nan, dtype=np.float64)

    total_rows = 0
    total_skipped = 0
    size_only_updates = 0

    # State carried across chunks
    carry_lt: int | None = None
    carry_bp: float | None = None
    carry_ba: float | None = None
    carry_ap: float | None = None
    carry_aa: float | None = None

    reader = pd.read_csv(
        file_path,
        compression="gzip",
        chunksize=CHUNK_ROWS,
        dtype=str,
    )

    for chunk in reader:
        rows = len(chunk)
        if rows == 0:
            continue

        lt = pd.to_numeric(chunk["local_timestamp"], errors="raise").values.astype(np.int64)

        # Check for timestamp decreases
        diffs = np.diff(lt)
        if (diffs < 0).any():
            n_decreases = int((diffs < 0).sum())
            raise ValueError(
                f"local_timestamp decreases detected: {n_decreases} occurrences"
            )

        bp = pd.to_numeric(chunk["bid_price"], errors="coerce").values.astype(np.float64)
        ba = pd.to_numeric(chunk["bid_amount"], errors="coerce").values.astype(np.float64)
        ap = pd.to_numeric(chunk["ask_price"], errors="coerce").values.astype(np.float64)
        aa = pd.to_numeric(chunk["ask_amount"], errors="coerce").values.astype(np.float64)

        total_rows += rows

        # Prepend carry row for cross-chunk OFI continuity
        if carry_lt is not None:
            lt = np.concatenate([[carry_lt], lt])
            bp = np.concatenate([[carry_bp], bp])
            ba = np.concatenate([[carry_ba], ba])
            ap = np.concatenate([[carry_ap], ap])
            aa = np.concatenate([[carry_aa], aa])

        # Size-only updates: both bid_price and ask_price unchanged from previous
        if len(lt) >= 2:
            bp_same = bp[1:] == bp[:-1]
            ap_same = ap[1:] == ap[:-1]
            both_valid = np.isfinite(bp[1:]) & np.isfinite(bp[:-1])
            both_valid &= np.isfinite(ap[1:]) & np.isfinite(ap[:-1])
            size_only_updates += int((bp_same & ap_same & both_valid).sum())

        # Compute OFI events
        ts_ev, ofi_ev, skipped = compute_ofi_events(lt, bp, ba, ap, aa)
        total_skipped += skipped

        # Assign OFI events to intervals
        # A boundary-timestamp event belongs to the NEXT interval
        for i in range(len(ts_ev)):
            if np.isnan(ofi_ev[i]):
                continue
            # interval index: floor((ts - day_start) / interval_us)
            # but boundary events go to next interval
            offset = ts_ev[i] - day_start
            if offset % interval_us == 0 and offset > 0:
                idx = offset // interval_us  # next interval
            else:
                idx = offset // interval_us
            if 0 <= idx < n_intervals:
                ofi_accum[idx] += ofi_ev[i]

        # Update mid_end for each interval that has quotes
        # mid_end_t = mid from LAST row with local_timestamp strictly before t0+1s
        for i in range(len(lt)):
            t = lt[i]
            mid_bp = bp[i]
            mid_ap = ap[i]
            if not (np.isfinite(mid_bp) and np.isfinite(mid_ap)):
                continue
            mid = (mid_bp + mid_ap) / 2.0
            # This row is "strictly before" interval boundary (idx+1)*interval_us + day_start
            offset = t - day_start
            if offset % interval_us == 0:
                # Exactly on a boundary: contributes to the interval starting here
                # as "last row strictly before the NEXT boundary"
                idx = offset // interval_us
            else:
                idx = offset // interval_us
            if 0 <= idx < n_intervals:
                mid_end[idx] = mid

        # Carry last row for next chunk
        last = len(lt) - 1
        carry_lt = int(lt[last])
        carry_bp = float(bp[last])
        carry_ba = float(ba[last])
        carry_ap = float(ap[last])
        carry_aa = float(aa[last])

    # Forward-fill mid_end for intervals with no quotes
    for i in range(1, n_intervals):
        if np.isnan(mid_end[i]):
            mid_end[i] = mid_end[i - 1]

    # dmid_t = mid_end_t - mid_end_{t-1}
    dmid = np.full(n_intervals, np.nan, dtype=np.float64)
    for i in range(1, n_intervals):
        if np.isfinite(mid_end[i]) and np.isfinite(mid_end[i - 1]):
            dmid[i] = mid_end[i] - mid_end[i - 1]

    # Interval start timestamps
    interval_starts = np.arange(n_intervals, dtype=np.int64) * interval_us + day_start

    # Drop leading intervals with no valid mid yet
    first_valid = 0
    for i in range(n_intervals):
        if np.isfinite(dmid[i]):
            first_valid = i
            break
    else:
        first_valid = n_intervals

    dropped_leading = first_valid
    interval_starts = interval_starts[first_valid:]
    ofi_out = ofi_accum[first_valid:]
    dmid_out = dmid[first_valid:]

    # Count empty intervals (OFI==0 and dmid==0, both valid)
    valid_mask = np.isfinite(dmid_out)
    empty_intervals = int(((ofi_out[valid_mask] == 0) & (dmid_out[valid_mask] == 0)).sum())

    diagnostics = {
        "total_rows": total_rows,
        "total_skipped_events": total_skipped,
        "dropped_leading_intervals": dropped_leading,
        "empty_intervals": empty_intervals,
        "size_only_updates": size_only_updates,
        "n_intervals": len(interval_starts),
    }

    return interval_starts, ofi_out, dmid_out, diagnostics
