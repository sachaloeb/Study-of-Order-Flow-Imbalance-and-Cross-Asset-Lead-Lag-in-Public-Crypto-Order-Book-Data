# Decision Log

## D-001: Status of 2026-11-01 in holdout A

- **Status:** RESOLVED (option b)
- **Owner:** Sacha
- **Date raised:** 2026-11-30
- **Date resolved:** 2026-12-02

**Context:** 2026-11-01 is listed as the last day of locked holdout A (hash-only until the one-shot holdout run), yet the Week-0/1 plan downloads it and plots a figure from it.

**Options:**

(a) Amend the pre-registration before the `prereg-v1` freeze to declare 2026-11-01 a "seen pilot day" and shrink holdout A to 4 days (Jul–Oct 1).

(b) Keep it in holdout A and make the first figure from a development-set day instead.

**Decision:** Option (b). 2026-11-01 stays in holdout A (5 days: Jul–Nov 1). The pilot date is changed to 2026-06-01 (a development-set day). The pipeline sanity figure uses 2026-06-01 only.

**Disclosure:** Milestone 0's `verify` step parsed the 2026-11-01 files and recorded structural counts only: row counts, max timestamp gap, crossed/locked quotes, NaN counts, timestamp ordering, non-positive prices/amounts. No returns, spreads, mid prices, OFI, or any signal-related statistic were computed on these files. From this point forward, the 2026-11-01 files have manifest role `holdout_A_hash_only` and are never parsed — only their SHA-256 hash is verified against the manifest.

## D-002: .npz added to .gitignore

- **Status:** RESOLVED
- **Owner:** Sacha
- **Date:** 2026-12-02

Interim cached files (*.npz) are stored under data/interim/ which is already git-ignored by directory. Added *.npz to .gitignore as a belt-and-suspenders measure consistent with the existing *.csv, *.csv.gz, *.parquet patterns.
