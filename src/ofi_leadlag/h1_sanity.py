"""H1 sanity check: contemporaneous OFI vs mid-price change figure."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import yaml  # noqa: E402

from ofi_leadlag import manifest as mf  # noqa: E402
from ofi_leadlag.config import REPO_ROOT, DataConfig, StudyConfig  # noqa: E402
from ofi_leadlag.ofi import process_quotes_file  # noqa: E402

logger = logging.getLogger(__name__)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(256 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_sanity_config() -> dict[str, Any]:
    path = REPO_ROOT / "config" / "sanity_h1.yaml"
    return yaml.safe_load(path.read_text())


def _fit_ols(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """Fit y = a + b*x via numpy lstsq. Returns (intercept, slope)."""
    design = np.column_stack([np.ones(len(x)), x])
    result, _, _, _ = np.linalg.lstsq(design, y, rcond=None)
    return float(result[0]), float(result[1])


def _r2_vs_zero(y: np.ndarray, yhat: np.ndarray) -> float:
    """R² against the zero forecast: 1 - sum((y-yhat)²) / sum(y²)."""
    ss_res = float(np.sum((y - yhat) ** 2))
    ss_tot = float(np.sum(y ** 2))
    if ss_tot == 0:
        return 0.0
    return 1.0 - ss_res / ss_tot


def _r2_vs_mean(y: np.ndarray, yhat: np.ndarray) -> float:
    """R² against the train-mean forecast."""
    ss_res = float(np.sum((y - yhat) ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    if ss_tot == 0:
        return 0.0
    return 1.0 - ss_res / ss_tot


def run_sanity_check(
    data_cfg: DataConfig,
    study_cfg: StudyConfig,
) -> dict[str, Any]:
    """Run the H1 sanity check for the pilot date.

    Returns a sidecar dict with all diagnostics.
    """
    t0 = time.time()
    san = _load_sanity_config()
    date = data_cfg.pilot_date
    interval_us = san["interval_s"] * 1_000_000
    cutoff_time = san["train_cutoff_utc"]  # "12:00:00"
    n_bins = san["n_bins"]

    # Validate date is in development split
    from ofi_leadlag.config import _parse_date
    pilot = _parse_date(date)
    if pilot not in study_cfg.splits.development:
        raise ValueError(f"Date {date} is not in the development split")
    if pilot in study_cfg.splits.holdout_a:
        raise ValueError(f"Date {date} is in holdout A — cannot process")
    if pilot in study_cfg.splits.holdout_b:
        raise ValueError(f"Date {date} is in holdout B — cannot process")

    # Compute cutoff in microseconds
    from ofi_leadlag.ofi import _day_start_us
    day_start = _day_start_us(date)
    h, m, s = (int(x) for x in cutoff_time.split(":"))
    cutoff_us = day_start + (h * 3600 + m * 60 + s) * 1_000_000

    # Load manifest for SHA-256 info
    manifest_path = REPO_ROOT / data_cfg.manifest_path
    man = mf.load(manifest_path)

    results: dict[str, Any] = {
        "date": date,
        "interval_s": san["interval_s"],
        "train_cutoff_utc": cutoff_time,
        "n_bins": n_bins,
        "instruments": {},
    }

    for symbol in data_cfg.symbols:
        fname = f"binance-futures_quotes_{date}_{symbol}.csv.gz"
        file_path = REPO_ROOT / data_cfg.raw_dir / fname
        rel_path = f"{data_cfg.raw_dir}/{fname}"

        if not file_path.exists():
            raise FileNotFoundError(f"Quotes file not found: {file_path}")

        # Get manifest SHA-256
        file_sha = man.get("files", {}).get(rel_path, {}).get("sha256", "unknown")

        logger.info("Processing %s ...", fname)
        interval_starts, ofi, dmid, diag = process_quotes_file(
            file_path, date, interval_us,
        )

        # Valid intervals (dmid is finite)
        valid = np.isfinite(dmid)
        iv_starts = interval_starts[valid]
        ofi_v = ofi[valid]
        dmid_v = dmid[valid]

        # Train/test split
        train_mask = iv_starts < cutoff_us
        test_mask = ~train_mask

        ofi_train, dmid_train = ofi_v[train_mask], dmid_v[train_mask]
        ofi_test, dmid_test = ofi_v[test_mask], dmid_v[test_mask]
        n_train = int(train_mask.sum())
        n_test = int(test_mask.sum())

        # Fit OLS on train
        a_train, b_train = _fit_ols(ofi_train, dmid_train)
        yhat_train = a_train + b_train * ofi_train
        yhat_test = a_train + b_train * ofi_test

        # Metrics
        r2_train = _r2_vs_mean(dmid_train, yhat_train)
        r2_test_zero = _r2_vs_zero(dmid_test, yhat_test)
        r2_test_mean = _r2_vs_mean(dmid_test, yhat_test)
        corr_test = float(np.corrcoef(dmid_test, yhat_test)[0, 1]) if n_test > 1 else 0.0

        # Robustness: swap roles
        a_swap, b_swap = _fit_ols(ofi_test, dmid_test)
        yhat_swap = a_swap + b_swap * ofi_train
        r2_swap_zero = _r2_vs_zero(dmid_train, yhat_swap)

        sanity_pass = (b_train > 0) and (r2_test_zero > 0)

        instr_result = {
            "file_sha256": file_sha,
            "slope": b_train,
            "intercept": a_train,
            "r2_train": r2_train,
            "r2_test_vs_zero": r2_test_zero,
            "r2_test_vs_mean": r2_test_mean,
            "corr_test": corr_test,
            "n_train": n_train,
            "n_test": n_test,
            "sanity_pass": sanity_pass,
            "robustness_swap_r2_vs_zero": r2_swap_zero,
            "diagnostics": diag,
        }
        results["instruments"][symbol] = instr_result

        logger.info(
            "  %s: slope=%.6f, OOS R²(zero)=%.6f, sanity_pass=%s",
            symbol, b_train, r2_test_zero, sanity_pass,
        )

    # Record config and package info
    results["config_sha256"] = {
        "data.yaml": _sha256_file(REPO_ROOT / "config" / "data.yaml"),
        "study.yaml": _sha256_file(REPO_ROOT / "config" / "study.yaml"),
        "sanity_h1.yaml": _sha256_file(REPO_ROOT / "config" / "sanity_h1.yaml"),
    }
    results["run_utc"] = datetime.now(UTC).isoformat()
    results["elapsed_s"] = round(time.time() - t0, 2)

    import numpy as _np
    import pandas as _pd
    results["package_versions"] = {
        "numpy": _np.__version__,
        "pandas": _pd.__version__,
        "matplotlib": matplotlib.__version__,
    }

    return results


def make_figure(results: dict[str, Any]) -> None:
    """Generate the H1 sanity figure from results."""
    san = _load_sanity_config()
    n_bins = san["n_bins"]
    ci_z = san["ci_z"]
    date = results["date"]

    fig_dir = REPO_ROOT / "reports" / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    symbols = list(results["instruments"].keys())
    fig, axes = plt.subplots(1, len(symbols), figsize=(7 * len(symbols), 5))
    if len(symbols) == 1:
        axes = [axes]

    # Reprocess to get raw data for plotting (test half only)
    from ofi_leadlag.ofi import _day_start_us, process_quotes_file
    data_cfg = DataConfig.load()
    interval_us = san["interval_s"] * 1_000_000
    day_start = _day_start_us(date)
    cutoff_time = san["train_cutoff_utc"]
    h, m, s = (int(x) for x in cutoff_time.split(":"))
    cutoff_us = day_start + (h * 3600 + m * 60 + s) * 1_000_000

    for ax, symbol in zip(axes, symbols):
        fname = f"binance-futures_quotes_{date}_{symbol}.csv.gz"
        file_path = REPO_ROOT / data_cfg.raw_dir / fname

        interval_starts, ofi, dmid, _ = process_quotes_file(
            file_path, date, interval_us,
        )
        valid = np.isfinite(dmid)
        iv_starts = interval_starts[valid]
        ofi_v = ofi[valid]
        dmid_v = dmid[valid]

        # Test half only for points
        test_mask = iv_starts >= cutoff_us
        ofi_test = ofi_v[test_mask]
        dmid_test = dmid_v[test_mask]

        # Train for the OLS line
        train_mask = iv_starts < cutoff_us
        ofi_train = ofi_v[train_mask]
        dmid_train = dmid_v[train_mask]
        a, b = _fit_ols(ofi_train, dmid_train)

        # Binning: OFI==0 is its own bin, rest are quantile bins
        zero_mask = ofi_test == 0
        nonzero_ofi = ofi_test[~zero_mask]
        nonzero_dmid = dmid_test[~zero_mask]

        bin_means_x: list[float] = []
        bin_means_y: list[float] = []
        bin_se_y: list[float] = []

        # OFI==0 bin
        if zero_mask.sum() > 0:
            bin_means_x.append(0.0)
            bin_means_y.append(float(np.mean(dmid_test[zero_mask])))
            n_zero = int(zero_mask.sum())
            se = float(np.std(dmid_test[zero_mask], ddof=1)) / np.sqrt(n_zero) if n_zero > 1 else 0
            bin_se_y.append(se)

        # Quantile bins for nonzero OFI
        if len(nonzero_ofi) > 0:
            quantiles = np.linspace(0, 1, n_bins + 1)
            edges = np.quantile(nonzero_ofi, quantiles)
            for i in range(n_bins):
                lo, hi = edges[i], edges[i + 1]
                if i < n_bins - 1:
                    mask = (nonzero_ofi >= lo) & (nonzero_ofi < hi)
                else:
                    mask = (nonzero_ofi >= lo) & (nonzero_ofi <= hi)
                if mask.sum() == 0:
                    continue
                bx = float(np.mean(nonzero_ofi[mask]))
                by = float(np.mean(nonzero_dmid[mask]))
                n_b = int(mask.sum())
                se = float(np.std(nonzero_dmid[mask], ddof=1)) / np.sqrt(n_b) if n_b > 1 else 0
                bin_means_x.append(bx)
                bin_means_y.append(by)
                bin_se_y.append(se)

        bx_arr = np.array(bin_means_x)
        by_arr = np.array(bin_means_y)
        bse_arr = np.array(bin_se_y)

        # Plot points with error bars
        ax.errorbar(
            bx_arr, by_arr, yerr=ci_z * bse_arr,
            fmt="o", markersize=3, capsize=2, color="#0072B2",
            label="Test-half bin means", zorder=2,
        )

        # OLS line from train fit
        x_line = np.linspace(bx_arr.min(), bx_arr.max(), 100)
        y_line = a + b * x_line
        ax.plot(x_line, y_line, "-", color="#D55E00", linewidth=1.5,
                label="Train-fitted OLS", zorder=1)

        # Annotations
        r = results["instruments"][symbol]
        ax.set_title(symbol, fontsize=11)
        ax.set_xlabel("OFI (base-asset amount)")
        ax.set_ylabel("\u0394mid (USDT)")

        txt = (
            f"slope = {r['slope']:.4g}\n"
            f"OOS R\u00b2 (vs 0) = {r['r2_test_vs_zero']:.4f}\n"
            f"n_train = {r['n_train']}, n_test = {r['n_test']}"
        )
        ax.text(
            0.03, 0.97, txt, transform=ax.transAxes,
            fontsize=8, verticalalignment="top",
            bbox={"boxstyle": "round", "facecolor": "wheat", "alpha": 0.5},
        )

        ax.legend(fontsize=8, loc="lower right")
        ax.axhline(0, color="grey", linewidth=0.5, zorder=0)
        ax.axvline(0, color="grey", linewidth=0.5, zorder=0)

    fig.suptitle(
        f"Contemporaneous OFI vs mid change, {san['interval_s']} s, {date}\n"
        "(development day): pipeline sanity check, not a hypothesis test",
        fontsize=10,
    )
    fig.tight_layout()

    base = f"h1_sanity_{date}"
    fig.savefig(fig_dir / f"{base}.png", dpi=san["figure_dpi"])
    fig.savefig(fig_dir / f"{base}.pdf")
    plt.close(fig)

    # Save sidecar JSON
    with open(fig_dir / f"{base}.json", "w") as f:
        json.dump(results, f, indent=2, sort_keys=True)
        f.write("\n")

    logger.info("Figure saved to reports/figures/%s.{png,pdf,json}", base)
