"""Tests for verify module using synthetic gzipped CSV files."""

from __future__ import annotations

import gzip
from pathlib import Path

from ofi_leadlag.verify import verify_file, verify_hash_only

# 2026-11-01 00:00:00 UTC in microseconds
DAY_START_US = 1_793_491_200_000_000
HOUR_US = 3_600_000_000


def _write_gz_csv(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(content.encode()))


# ---------------------------------------------------------------------------
# FAIL conditions
# ---------------------------------------------------------------------------

class TestVerifyFails:
    def test_wrong_header(self, tmp_path: Path) -> None:
        p = tmp_path / "bad_header.csv.gz"
        _write_gz_csv(p, "wrong,columns\n1,2\n")
        checks = verify_file(
            p, expected_exchange="binance-futures", expected_symbol="BTCUSDT",
            data_type="trades", date="2026-11-01",
        )
        assert not checks["passed"]
        assert any("Header mismatch" in f for f in checks["fails"])

    def test_wrong_exchange(self, tmp_path: Path) -> None:
        ts = DAY_START_US + HOUR_US
        p = tmp_path / "bad_exchange.csv.gz"
        _write_gz_csv(p, (
            "exchange,symbol,timestamp,local_timestamp,id,side,price,amount\n"
            f"wrong-exchange,BTCUSDT,{ts},{ts},1,buy,50000,0.1\n"
        ))
        checks = verify_file(
            p, expected_exchange="binance-futures", expected_symbol="BTCUSDT",
            data_type="trades", date="2026-11-01",
        )
        assert not checks["passed"]
        assert any("exchange" in f for f in checks["fails"])

    def test_wrong_symbol(self, tmp_path: Path) -> None:
        ts = DAY_START_US + HOUR_US
        p = tmp_path / "bad_symbol.csv.gz"
        _write_gz_csv(p, (
            "exchange,symbol,timestamp,local_timestamp,id,side,price,amount\n"
            f"binance-futures,WRONG,{ts},{ts},1,buy,50000,0.1\n"
        ))
        checks = verify_file(
            p, expected_exchange="binance-futures", expected_symbol="BTCUSDT",
            data_type="trades", date="2026-11-01",
        )
        assert not checks["passed"]
        assert any("symbol" in f for f in checks["fails"])

    def test_timestamp_outside_day(self, tmp_path: Path) -> None:
        ts = DAY_START_US - 1  # one microsecond before the day
        p = tmp_path / "bad_ts.csv.gz"
        _write_gz_csv(p, (
            "exchange,symbol,timestamp,local_timestamp,id,side,price,amount\n"
            f"binance-futures,BTCUSDT,{ts},{ts},1,buy,50000,0.1\n"
        ))
        checks = verify_file(
            p, expected_exchange="binance-futures", expected_symbol="BTCUSDT",
            data_type="trades", date="2026-11-01",
        )
        assert not checks["passed"]
        assert any("local_timestamp outside" in f for f in checks["fails"])

    def test_zero_rows(self, tmp_path: Path) -> None:
        p = tmp_path / "empty.csv.gz"
        _write_gz_csv(p, "exchange,symbol,timestamp,local_timestamp,id,side,price,amount\n")
        checks = verify_file(
            p, expected_exchange="binance-futures", expected_symbol="BTCUSDT",
            data_type="trades", date="2026-11-01",
        )
        assert not checks["passed"]
        assert any("zero rows" in f for f in checks["fails"])

    def test_invalid_side(self, tmp_path: Path) -> None:
        ts = DAY_START_US + HOUR_US
        p = tmp_path / "bad_side.csv.gz"
        _write_gz_csv(p, (
            "exchange,symbol,timestamp,local_timestamp,id,side,price,amount\n"
            f"binance-futures,BTCUSDT,{ts},{ts},1,INVALID,50000,0.1\n"
        ))
        checks = verify_file(
            p, expected_exchange="binance-futures", expected_symbol="BTCUSDT",
            data_type="trades", date="2026-11-01",
        )
        assert not checks["passed"]
        assert any("side" in f.lower() for f in checks["fails"])

    def test_sha256_mismatch(self, tmp_path: Path) -> None:
        ts = DAY_START_US + HOUR_US
        p = tmp_path / "sha_mismatch.csv.gz"
        _write_gz_csv(p, (
            "exchange,symbol,timestamp,local_timestamp,id,side,price,amount\n"
            f"binance-futures,BTCUSDT,{ts},{ts},1,buy,50000,0.1\n"
        ))
        checks = verify_file(
            p, expected_exchange="binance-futures", expected_symbol="BTCUSDT",
            data_type="trades", date="2026-11-01",
            manifest_sha256="0" * 64,
        )
        assert not checks["passed"]
        assert any("SHA-256" in f for f in checks["fails"])


# ---------------------------------------------------------------------------
# REPORT conditions (pass but counted)
# ---------------------------------------------------------------------------

class TestVerifyReports:
    def test_trades_reports(self, tmp_path: Path) -> None:
        ts1 = DAY_START_US + HOUR_US
        ts2 = ts1 + 1_000_000  # 1 second later
        ts3 = ts2 - 500_000  # decrease (0.5s back)
        p = tmp_path / "trades.csv.gz"
        _write_gz_csv(p, (
            "exchange,symbol,timestamp,local_timestamp,id,side,price,amount\n"
            f"binance-futures,BTCUSDT,{ts1},{ts1},1,buy,50000,0.1\n"
            f"binance-futures,BTCUSDT,{ts2},{ts2},2,sell,50001,0.2\n"
            f"binance-futures,BTCUSDT,{ts3},{ts3},3,buy,50002,0.3\n"
        ))
        checks = verify_file(
            p, expected_exchange="binance-futures", expected_symbol="BTCUSDT",
            data_type="trades", date="2026-11-01",
        )
        assert checks["passed"]
        r = checks["reports"]
        assert r["row_count"] == 3
        assert r["ts_decrease_count"] >= 1
        assert r["first_local_timestamp"] == ts1
        assert r["last_local_timestamp"] == ts3

    def test_quotes_crossed(self, tmp_path: Path) -> None:
        ts = DAY_START_US + HOUR_US
        p = tmp_path / "quotes.csv.gz"
        _write_gz_csv(p, (
            "exchange,symbol,timestamp,local_timestamp,ask_amount,ask_price,bid_price,bid_amount\n"
            f"binance-futures,ETHUSDT,{ts},{ts},1.0,50000,50001,2.0\n"  # crossed: bid > ask
            f"binance-futures,ETHUSDT,{ts+1},{ts+1},1.0,50001,50000,2.0\n"  # normal
        ))
        checks = verify_file(
            p, expected_exchange="binance-futures", expected_symbol="ETHUSDT",
            data_type="quotes", date="2026-11-01",
        )
        assert checks["passed"]
        assert checks["reports"]["crossed_locked_quotes"] == 1

    def test_quotes_nan_counts(self, tmp_path: Path) -> None:
        ts = DAY_START_US + HOUR_US
        p = tmp_path / "quotes_nan.csv.gz"
        _write_gz_csv(p, (
            "exchange,symbol,timestamp,local_timestamp,ask_amount,ask_price,bid_price,bid_amount\n"
            f"binance-futures,ETHUSDT,{ts},{ts},,50000,,\n"  # empty cols
        ))
        checks = verify_file(
            p, expected_exchange="binance-futures", expected_symbol="ETHUSDT",
            data_type="quotes", date="2026-11-01",
        )
        assert checks["passed"]
        nans = checks["reports"]["nan_counts"]
        assert nans.get("ask_amount", 0) >= 1
        assert nans.get("bid_price", 0) >= 1
        assert nans.get("bid_amount", 0) >= 1


# ---------------------------------------------------------------------------
# Hash-only role tests
# ---------------------------------------------------------------------------

class TestVerifyHashOnly:
    def test_hash_only_passes_with_correct_hash(self, tmp_path: Path) -> None:
        """A file with correct hash passes, even if contents are garbage."""
        p = tmp_path / "garbage.csv.gz"
        p.write_bytes(b"this is not valid csv or gzip at all")
        import hashlib
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
        checks = verify_hash_only(p, manifest_sha256=sha)
        assert checks["passed"]
        assert checks["reports"] == {}  # no parsing happened

    def test_hash_only_fails_with_wrong_hash(self, tmp_path: Path) -> None:
        p = tmp_path / "garbage.csv.gz"
        p.write_bytes(b"some data")
        checks = verify_hash_only(p, manifest_sha256="0" * 64)
        assert not checks["passed"]
        assert any("SHA-256" in f for f in checks["fails"])

    def test_verify_file_with_different_date(self, tmp_path: Path) -> None:
        """verify_file derives UTC day window from the entry's own date."""
        # 2026-06-01 00:00:00 UTC = 1780272000 seconds
        ts_june = 1_780_272_000_000_000 + HOUR_US
        p = tmp_path / "june.csv.gz"
        _write_gz_csv(p, (
            "exchange,symbol,timestamp,local_timestamp,id,side,price,amount\n"
            f"binance-futures,BTCUSDT,{ts_june},{ts_june},1,buy,50000,0.1\n"
        ))
        checks = verify_file(
            p, expected_exchange="binance-futures", expected_symbol="BTCUSDT",
            data_type="trades", date="2026-06-01",
        )
        assert checks["passed"]
        assert checks["reports"]["row_count"] == 1
