"""Load and validate YAML config files into frozen dataclasses."""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO_ROOT / "config"

ALLOWED_DATA_TYPES = {"quotes", "trades"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_date(s: str) -> datetime.date:
    """Parse an ISO date string, raising ValueError on failure."""
    return datetime.date.fromisoformat(s)


def _first_of_month_dates(start: str, end: str) -> list[datetime.date]:
    """Generate first-of-month dates from *start* to *end* inclusive."""
    d = _parse_date(start)
    end_d = _parse_date(end)
    if d.day != 1 or end_d.day != 1:
        raise ValueError("first_of_month dates must have day==1")
    dates: list[datetime.date] = []
    while d <= end_d:
        dates.append(d)
        # advance to next month
        if d.month == 12:
            d = d.replace(year=d.year + 1, month=1)
        else:
            d = d.replace(month=d.month + 1)
    return dates


# ---------------------------------------------------------------------------
# Data config
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DataConfig:
    exchange: str
    symbols: list[str]
    data_types: list[str]
    pilot_date: str
    base_url: str
    raw_dir: str
    manifest_path: str

    @classmethod
    def load(cls, path: Path | None = None) -> DataConfig:
        path = path or CONFIG_DIR / "data.yaml"
        raw: dict[str, Any] = yaml.safe_load(path.read_text())
        cfg = cls(**raw)
        cfg.validate()
        return cfg

    def validate(self, study_cfg: StudyConfig | None = None) -> None:
        _parse_date(self.pilot_date)
        for s in self.symbols:
            if s != s.upper():
                raise ValueError(f"Symbol must be uppercase: {s}")
        for dt in self.data_types:
            if dt not in ALLOWED_DATA_TYPES:
                raise ValueError(f"Unknown data_type: {dt}")
        if study_cfg is not None:
            pilot = _parse_date(self.pilot_date)
            if pilot not in study_cfg.splits.development:
                raise ValueError(
                    f"pilot_date {self.pilot_date} is not in the development split"
                )


# ---------------------------------------------------------------------------
# Study config
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SplitDates:
    development: list[datetime.date]
    holdout_a: list[datetime.date]
    holdout_b: list[datetime.date]


@dataclass(frozen=True)
class StudyConfig:
    leader: str
    lagger: str
    horizons_s: list[int]
    feature_grid_ms: int
    ofi_windows_s: list[float]
    leader_lags_s_start: int
    leader_lags_s_stop: int
    hy_lag_grid_ms_start: int
    hy_lag_grid_ms_stop: int
    hy_lag_grid_ms_step: int
    walk_forward_train_days: int
    walk_forward_purge: str
    own_asset_corr_threshold: float
    hy_sign_stability_min_fraction: float
    max_quote_gap_s_exclusion: int
    alpha: float
    seed: int
    splits: SplitDates

    @classmethod
    def load(cls, path: Path | None = None) -> StudyConfig:
        path = path or CONFIG_DIR / "study.yaml"
        raw: dict[str, Any] = yaml.safe_load(path.read_text())

        # Parse splits
        sp = raw["splits"]
        dev = _first_of_month_dates(sp["development"]["start"], sp["development"]["end"])
        ha = _first_of_month_dates(sp["holdout_A"]["start"], sp["holdout_A"]["end"])
        hb = [_parse_date(d) for d in sp["holdout_B"]["dates"]]
        splits = SplitDates(development=dev, holdout_a=ha, holdout_b=hb)

        cfg = cls(
            leader=raw["leader"],
            lagger=raw["lagger"],
            horizons_s=raw["horizons_s"],
            feature_grid_ms=raw["feature_grid_ms"],
            ofi_windows_s=raw["ofi_windows_s"],
            leader_lags_s_start=raw["leader_lags_s"]["start"],
            leader_lags_s_stop=raw["leader_lags_s"]["stop"],
            hy_lag_grid_ms_start=raw["hy_lag_grid_ms"]["start"],
            hy_lag_grid_ms_stop=raw["hy_lag_grid_ms"]["stop"],
            hy_lag_grid_ms_step=raw["hy_lag_grid_ms"]["step"],
            walk_forward_train_days=raw["walk_forward"]["train_days"],
            walk_forward_purge=raw["walk_forward"]["purge"],
            own_asset_corr_threshold=raw["own_asset_corr_threshold"],
            hy_sign_stability_min_fraction=raw["hy_sign_stability_min_fraction"],
            max_quote_gap_s_exclusion=raw["max_quote_gap_s_exclusion"],
            alpha=raw["alpha"],
            seed=raw["seed"],
            splits=splits,
        )
        cfg.validate()
        return cfg

    def validate(self) -> None:
        for s in [self.leader, self.lagger]:
            if s != s.upper():
                raise ValueError(f"Symbol must be uppercase: {s}")
        if self.horizons_s != sorted(self.horizons_s):
            raise ValueError("horizons_s must be sorted")
        if any(h <= 0 for h in self.horizons_s):
            raise ValueError("horizons_s must be positive")

        # Splits must be ordered and pairwise disjoint
        all_dates = [
            ("development", self.splits.development),
            ("holdout_a", self.splits.holdout_a),
            ("holdout_b", self.splits.holdout_b),
        ]
        prev_max: datetime.date | None = None
        for name, dates in all_dates:
            if not dates:
                raise ValueError(f"Split {name} is empty")
            if prev_max is not None and min(dates) <= prev_max:
                raise ValueError(f"Split {name} overlaps with previous split")
            prev_max = max(dates)


# ---------------------------------------------------------------------------
# Costs config
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CostsConfig:
    taker_fee_bps: float
    source: str
    verified_on_binance: bool
    bnb_discount_fee_bps: float
    latencies_ms: list[int]
    cross_spread_at_decision: bool

    @classmethod
    def load(cls, path: Path | None = None) -> CostsConfig:
        path = path or CONFIG_DIR / "costs.yaml"
        raw: dict[str, Any] = yaml.safe_load(path.read_text())
        cfg = cls(**raw)
        cfg.validate()
        return cfg

    def validate(self) -> None:
        if self.taker_fee_bps < 0:
            raise ValueError("taker_fee_bps must be >= 0")
        if self.bnb_discount_fee_bps < 0:
            raise ValueError("bnb_discount_fee_bps must be >= 0")
        if self.latencies_ms != sorted(self.latencies_ms):
            raise ValueError("latencies_ms must be sorted")
        if any(lat < 0 for lat in self.latencies_ms):
            raise ValueError("latencies_ms must be non-negative")
