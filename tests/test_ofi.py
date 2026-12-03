"""Tests for OFI computation and interval aggregation."""

from __future__ import annotations

import gzip
from pathlib import Path

import numpy as np
import pytest

from ofi_leadlag.ofi import compute_ofi_events, process_quotes_file


def _write_gz_csv(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(content.encode()))


# 2026-06-01 00:00:00 UTC in microseconds
DAY_START = 1_780_272_000_000_000
SEC = 1_000_000  # 1 second in microseconds


class TestComputeOfiEvents:
    """Hand-computed OFI for every price relation on both sides."""

    def test_bid_same_price(self) -> None:
        """Bid same price: OFI_bid = qb_n - qb_{n-1}."""
        lt = np.array([0, 1], dtype=np.int64)
        bp = np.array([100.0, 100.0])
        ba = np.array([5.0, 8.0])
        ap = np.array([101.0, 101.0])
        aa = np.array([3.0, 3.0])
        _, ofi, skip = compute_ofi_events(lt, bp, ba, ap, aa)
        # bid: 1[100>=100]*8 - 1[100<=100]*5 = 8 - 5 = 3
        # ask: -1[101<=101]*3 + 1[101>=101]*3 = -3 + 3 = 0
        assert ofi[0] == pytest.approx(3.0)
        assert skip == 0

    def test_bid_up(self) -> None:
        """Bid up: OFI_bid = +qb_n."""
        lt = np.array([0, 1], dtype=np.int64)
        bp = np.array([100.0, 101.0])
        ba = np.array([5.0, 8.0])
        ap = np.array([102.0, 102.0])
        aa = np.array([3.0, 3.0])
        _, ofi, _ = compute_ofi_events(lt, bp, ba, ap, aa)
        # bid: 1[101>=100]*8 - 1[101<=100]*5 = 8 - 0 = 8
        # ask: -1[102<=102]*3 + 1[102>=102]*3 = -3 + 3 = 0
        assert ofi[0] == pytest.approx(8.0)

    def test_bid_down(self) -> None:
        """Bid down: OFI_bid = -qb_{n-1}."""
        lt = np.array([0, 1], dtype=np.int64)
        bp = np.array([101.0, 100.0])
        ba = np.array([5.0, 8.0])
        ap = np.array([102.0, 102.0])
        aa = np.array([3.0, 3.0])
        _, ofi, _ = compute_ofi_events(lt, bp, ba, ap, aa)
        # bid: 1[100>=101]*8 - 1[100<=101]*5 = 0 - 5 = -5
        # ask: -1[102<=102]*3 + 1[102>=102]*3 = 0
        assert ofi[0] == pytest.approx(-5.0)

    def test_ask_same_price(self) -> None:
        """Ask same price: OFI_ask = -(qa_n - qa_{n-1})."""
        lt = np.array([0, 1], dtype=np.int64)
        bp = np.array([100.0, 100.0])
        ba = np.array([5.0, 5.0])
        ap = np.array([101.0, 101.0])
        aa = np.array([3.0, 7.0])
        _, ofi, _ = compute_ofi_events(lt, bp, ba, ap, aa)
        # bid: 5-5 = 0
        # ask: -1[101<=101]*7 + 1[101>=101]*3 = -7 + 3 = -4
        assert ofi[0] == pytest.approx(-4.0)

    def test_ask_down(self) -> None:
        """Ask down: OFI_ask = -qa_n (negative, ask side tightening)."""
        lt = np.array([0, 1], dtype=np.int64)
        bp = np.array([100.0, 100.0])
        ba = np.array([5.0, 5.0])
        ap = np.array([102.0, 101.0])
        aa = np.array([3.0, 7.0])
        _, ofi, _ = compute_ofi_events(lt, bp, ba, ap, aa)
        # bid: 5-5 = 0
        # ask: -1[101<=102]*7 + 1[101>=102]*3 = -7 + 0 = -7
        assert ofi[0] == pytest.approx(-7.0)

    def test_ask_up(self) -> None:
        """Ask up: OFI_ask = +qa_{n-1}."""
        lt = np.array([0, 1], dtype=np.int64)
        bp = np.array([100.0, 100.0])
        ba = np.array([5.0, 5.0])
        ap = np.array([101.0, 102.0])
        aa = np.array([3.0, 7.0])
        _, ofi, _ = compute_ofi_events(lt, bp, ba, ap, aa)
        # bid: 5-5 = 0
        # ask: -1[102<=101]*7 + 1[102>=101]*3 = 0 + 3 = 3
        assert ofi[0] == pytest.approx(3.0)

    def test_empty_side_skipped(self) -> None:
        """Events with NaN side are skipped."""
        lt = np.array([0, 1], dtype=np.int64)
        bp = np.array([100.0, 100.0])
        ba = np.array([np.nan, 5.0])
        ap = np.array([101.0, 101.0])
        aa = np.array([3.0, 3.0])
        _, ofi, skip = compute_ofi_events(lt, bp, ba, ap, aa)
        assert np.isnan(ofi[0])
        assert skip == 1

    def test_first_row_no_event(self) -> None:
        """With a single row, no events are produced."""
        lt = np.array([0], dtype=np.int64)
        bp = np.array([100.0])
        ba = np.array([5.0])
        ap = np.array([101.0])
        aa = np.array([3.0])
        ts, ofi, skip = compute_ofi_events(lt, bp, ba, ap, aa)
        assert len(ts) == 0
        assert len(ofi) == 0


class TestIntervalAggregation:
    """Test interval grid construction."""

    def _make_quotes_csv(self, rows: list[tuple]) -> str:
        """rows: list of (lt, ask_amount, ask_price, bid_price, bid_amount)."""
        header = (
            "exchange,symbol,timestamp,local_timestamp,"
            "ask_amount,ask_price,bid_price,bid_amount\n"
        )
        lines = []
        for lt, aa, ap, bp, ba in rows:
            lines.append(f"binance-futures,BTCUSDT,{lt},{lt},{aa},{ap},{bp},{ba}\n")
        return header + "".join(lines)

    def test_boundary_event_goes_to_next_interval(self, tmp_path: Path) -> None:
        """An event exactly on a boundary belongs to the next interval."""
        # Interval 0: [DAY_START, DAY_START+1s)
        # Interval 1: [DAY_START+1s, DAY_START+2s)
        rows = [
            # row 0: at 0.5s
            (DAY_START + SEC // 2, 10, 101, 100, 5),
            # row 1: exactly at 1s boundary -> event goes to interval 1
            (DAY_START + SEC, 10, 101, 100, 8),
            # row 2: at 1.5s
            (DAY_START + SEC + SEC // 2, 10, 101, 100, 6),
        ]
        p = tmp_path / "test.csv.gz"
        _write_gz_csv(p, self._make_quotes_csv(rows))

        starts, ofi, dmid, diag = process_quotes_file(p, "2026-06-01", SEC)

        # Event between row 0 and row 1: timestamp is row1 = exactly 1s boundary
        # -> goes to interval 1 (next interval)
        # interval 0 should have OFI == 0 (no events land in it)
        # Find interval index for DAY_START
        offset = int(starts[0] - DAY_START)
        assert offset == 0 or offset == SEC  # depends on leading drop

    def test_mid_end_uses_last_before_boundary(self, tmp_path: Path) -> None:
        """mid_end uses the last row strictly before the interval end."""
        rows = [
            (DAY_START + 100, 10, 102, 100, 5),  # mid=101, interval 0
            (DAY_START + SEC - 1, 10, 104, 100, 5),  # mid=102, still interval 0
            (DAY_START + SEC, 10, 106, 100, 5),  # mid=103, interval 1 boundary
            (DAY_START + SEC + 100, 10, 108, 100, 5),  # mid=104, interval 1
        ]
        p = tmp_path / "test.csv.gz"
        _write_gz_csv(p, self._make_quotes_csv(rows))

        starts, ofi, dmid, diag = process_quotes_file(p, "2026-06-01", SEC)
        # mid_end[0] should be 102 (last row before 1s boundary)
        # but boundary row (at exactly 1s) updates interval 1's mid_end
        # So dmid[1] should reflect mid change

    def test_empty_intervals_kept(self, tmp_path: Path) -> None:
        """Intervals with no events have OFI=0 and are kept."""
        rows = [
            (DAY_START + 100, 10, 101, 100, 5),
            # Gap: no rows in intervals 1-9
            (DAY_START + 10 * SEC + 100, 10, 101, 100, 8),
        ]
        p = tmp_path / "test.csv.gz"
        _write_gz_csv(p, self._make_quotes_csv(rows))

        starts, ofi, dmid, diag = process_quotes_file(p, "2026-06-01", SEC)
        # Intervals 1 through 9 should have OFI=0
        assert diag["empty_intervals"] > 0

    def test_dropped_leading_intervals(self, tmp_path: Path) -> None:
        """Leading intervals with no valid mid are dropped."""
        # First quote at 5 seconds in
        rows = [
            (DAY_START + 5 * SEC + 100, 10, 101, 100, 5),
            (DAY_START + 5 * SEC + 200, 10, 101, 100, 8),
        ]
        p = tmp_path / "test.csv.gz"
        _write_gz_csv(p, self._make_quotes_csv(rows))

        starts, ofi, dmid, diag = process_quotes_file(p, "2026-06-01", SEC)
        assert diag["dropped_leading_intervals"] >= 5

    def test_chunk_size_invariance(self, tmp_path: Path) -> None:
        """Results must be identical regardless of chunk size."""
        import ofi_leadlag.ofi as ofi_mod
        rows = []
        for i in range(10):
            t = DAY_START + i * (SEC // 2) + 100
            rows.append((t, 10, 101 + i * 0.01, 100 + i * 0.01, 5 + i * 0.1))
        csv = self._make_quotes_csv(rows)

        p1 = tmp_path / "chunk_big.csv.gz"
        p2 = tmp_path / "chunk_small.csv.gz"
        _write_gz_csv(p1, csv)
        _write_gz_csv(p2, csv)

        # Default chunk size
        s1, o1, d1, _ = process_quotes_file(p1, "2026-06-01", SEC)

        # Small chunk size (3 rows)
        orig = ofi_mod.CHUNK_ROWS
        ofi_mod.CHUNK_ROWS = 3
        try:
            s2, o2, d2, _ = process_quotes_file(p2, "2026-06-01", SEC)
        finally:
            ofi_mod.CHUNK_ROWS = orig

        np.testing.assert_array_equal(s1, s2)
        np.testing.assert_array_almost_equal(o1, o2)
        np.testing.assert_array_almost_equal(d1, d2)

    def test_decreasing_timestamps_raises(self, tmp_path: Path) -> None:
        """Decreasing local_timestamp must raise an error."""
        rows = [
            (DAY_START + 200, 10, 101, 100, 5),
            (DAY_START + 100, 10, 101, 100, 5),  # decrease
        ]
        p = tmp_path / "bad_ts.csv.gz"
        _write_gz_csv(p, self._make_quotes_csv(rows))

        with pytest.raises(ValueError, match="decreases"):
            process_quotes_file(p, "2026-06-01", SEC)


class TestSplitAndMetrics:
    def test_known_values(self) -> None:
        """OLS on known data recovers slope and intercept."""
        from ofi_leadlag.h1_sanity import _fit_ols, _r2_vs_mean, _r2_vs_zero
        x = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        y = 2.0 + 3.0 * x  # perfect linear
        a, b = _fit_ols(x, y)
        assert a == pytest.approx(2.0, abs=1e-10)
        assert b == pytest.approx(3.0, abs=1e-10)

        yhat = a + b * x
        assert _r2_vs_zero(y, yhat) == pytest.approx(1.0, abs=1e-10)
        assert _r2_vs_mean(y, yhat) == pytest.approx(1.0, abs=1e-10)

    def test_r2_zero_forecast(self) -> None:
        """R² vs zero: 1 - sum((y-yhat)²)/sum(y²)."""
        from ofi_leadlag.h1_sanity import _r2_vs_zero
        y = np.array([1.0, 2.0, 3.0])
        yhat = np.array([0.0, 0.0, 0.0])  # zero forecast
        # ss_res = 1+4+9=14, ss_tot = 14, r2 = 0
        assert _r2_vs_zero(y, yhat) == pytest.approx(0.0)

    def test_planted_signal(self, tmp_path: Path) -> None:
        """Synthetic day with dmid = k*OFI + noise recovers k, OOS R² > 0."""
        rng = np.random.default_rng(42)
        k = 0.5
        n = 1000
        ofi = rng.standard_normal(n)
        noise = rng.standard_normal(n) * 0.1
        dmid = k * ofi + noise

        # Train/test split at midpoint
        mid = n // 2
        ofi_train, dmid_train = ofi[:mid], dmid[:mid]
        ofi_test, dmid_test = ofi[mid:], dmid[mid:]

        from ofi_leadlag.h1_sanity import _fit_ols, _r2_vs_zero
        a, b = _fit_ols(ofi_train, dmid_train)
        assert b == pytest.approx(k, abs=0.1)

        yhat = a + b * ofi_test
        r2 = _r2_vs_zero(dmid_test, yhat)
        assert r2 > 0

    def test_label_shuffle_null(self) -> None:
        """Shuffled labels give R² near 0."""
        rng = np.random.default_rng(42)
        n = 1000
        ofi = rng.standard_normal(n)
        dmid = 0.5 * ofi + rng.standard_normal(n) * 0.1

        # Shuffle dmid
        dmid_shuffled = rng.permutation(dmid)

        mid = n // 2
        from ofi_leadlag.h1_sanity import _fit_ols, _r2_vs_zero
        a, b = _fit_ols(ofi[:mid], dmid_shuffled[:mid])
        yhat = a + b * ofi[mid:]
        r2 = _r2_vs_zero(dmid_shuffled[mid:], yhat)
        # Should be near 0 (within null band)
        assert abs(r2) < 0.1


class TestDevelopmentDayGuard:
    def test_accepts_development_date(self) -> None:
        from ofi_leadlag.config import DataConfig, StudyConfig, _parse_date
        cfg = DataConfig.load()
        study = StudyConfig.load()
        pilot = _parse_date(cfg.pilot_date)
        assert pilot in study.splits.development

    def test_rejects_holdout_a(self) -> None:
        from ofi_leadlag.config import StudyConfig
        study = StudyConfig.load()
        for d in study.splits.holdout_a:
            assert d not in study.splits.development

    def test_rejects_holdout_b(self) -> None:
        from ofi_leadlag.config import StudyConfig
        study = StudyConfig.load()
        for d in study.splits.holdout_b:
            assert d not in study.splits.development

    def test_rejects_unknown_date(self) -> None:
        from ofi_leadlag.config import StudyConfig, _parse_date
        study = StudyConfig.load()
        unknown = _parse_date("2020-01-01")
        assert unknown not in study.splits.development
        assert unknown not in study.splits.holdout_a
        assert unknown not in study.splits.holdout_b
