"""Tests for config loading and validation."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from ofi_leadlag.config import CostsConfig, DataConfig, StudyConfig


class TestDataConfig:
    def test_load_default(self) -> None:
        cfg = DataConfig.load()
        assert cfg.exchange == "binance-futures"
        assert cfg.symbols == ["BTCUSDT", "ETHUSDT"]
        assert cfg.data_types == ["quotes", "trades"]
        assert cfg.pilot_date == "2026-06-01"

    def test_invalid_symbol(self, tmp_path: Path) -> None:
        p = tmp_path / "data.yaml"
        p.write_text(textwrap.dedent("""\
            exchange: binance-futures
            symbols: [btcusdt]
            data_types: [trades]
            pilot_date: "2026-11-01"
            base_url: http://localhost
            raw_dir: data/raw
            manifest_path: data/manifests/raw_manifest.json
        """))
        with pytest.raises(ValueError, match="uppercase"):
            DataConfig.load(p)

    def test_invalid_data_type(self, tmp_path: Path) -> None:
        p = tmp_path / "data.yaml"
        p.write_text(textwrap.dedent("""\
            exchange: binance-futures
            symbols: [BTCUSDT]
            data_types: [orderbook]
            pilot_date: "2026-11-01"
            base_url: http://localhost
            raw_dir: data/raw
            manifest_path: data/manifests/raw_manifest.json
        """))
        with pytest.raises(ValueError, match="Unknown data_type"):
            DataConfig.load(p)


    def test_pilot_date_in_development(self) -> None:
        """pilot_date must be in the development split."""
        cfg = DataConfig.load()
        study = StudyConfig.load()
        cfg.validate(study_cfg=study)  # should not raise

    def test_pilot_date_not_in_development_raises(self, tmp_path: Path) -> None:
        p = tmp_path / "data.yaml"
        p.write_text(textwrap.dedent("""\
            exchange: binance-futures
            symbols: [BTCUSDT]
            data_types: [trades]
            pilot_date: "2026-11-01"
            base_url: http://localhost
            raw_dir: data/raw
            manifest_path: data/manifests/raw_manifest.json
        """))
        cfg = DataConfig.load(p)
        study = StudyConfig.load()
        with pytest.raises(ValueError, match="not in the development split"):
            cfg.validate(study_cfg=study)


class TestStudyConfig:
    def test_load_default(self) -> None:
        cfg = StudyConfig.load()
        assert cfg.leader == "BTCUSDT"
        assert cfg.lagger == "ETHUSDT"
        assert cfg.horizons_s == [1, 5, 10, 30]

    def test_split_counts_tripwire(self) -> None:
        """Deliberate tripwire: counts must match the pre-registration."""
        cfg = StudyConfig.load()
        assert len(cfg.splits.development) == 42, "development split should have 42 days"
        assert len(cfg.splits.holdout_a) == 5, "holdout_A split should have 5 days"
        assert len(cfg.splits.holdout_b) == 3, "holdout_B split should have 3 days"

    def test_splits_are_disjoint(self) -> None:
        cfg = StudyConfig.load()
        dev = set(cfg.splits.development)
        ha = set(cfg.splits.holdout_a)
        hb = set(cfg.splits.holdout_b)
        assert dev.isdisjoint(ha)
        assert dev.isdisjoint(hb)
        assert ha.isdisjoint(hb)

    def test_splits_are_ordered(self) -> None:
        cfg = StudyConfig.load()
        assert max(cfg.splits.development) < min(cfg.splits.holdout_a)
        assert max(cfg.splits.holdout_a) < min(cfg.splits.holdout_b)


class TestCostsConfig:
    def test_load_default(self) -> None:
        cfg = CostsConfig.load()
        assert cfg.taker_fee_bps == 5.0
        assert cfg.bnb_discount_fee_bps == 4.5
        assert cfg.latencies_ms == [0, 50, 100, 250]

    def test_negative_fee(self, tmp_path: Path) -> None:
        p = tmp_path / "costs.yaml"
        p.write_text(textwrap.dedent("""\
            taker_fee_bps: -1.0
            source: test
            verified_on_binance: false
            bnb_discount_fee_bps: 4.5
            latencies_ms: [0]
            cross_spread_at_decision: true
        """))
        with pytest.raises(ValueError, match="taker_fee_bps"):
            CostsConfig.load(p)

    def test_unsorted_latencies(self, tmp_path: Path) -> None:
        p = tmp_path / "costs.yaml"
        p.write_text(textwrap.dedent("""\
            taker_fee_bps: 5.0
            source: test
            verified_on_binance: false
            bnb_discount_fee_bps: 4.5
            latencies_ms: [100, 50]
            cross_spread_at_decision: true
        """))
        with pytest.raises(ValueError, match="sorted"):
            CostsConfig.load(p)
