# Order-Flow Imbalance and Cross-Asset Lead-Lag in Crypto Order Books

A pre-registered study of order-flow imbalance (OFI) and cross-asset lead-lag relationships using public order-book data from Tardis.dev. The primary pair is BTCUSDT (leader) and ETHUSDT (lagger) on Binance USDⓈ-M perpetual futures.

## Quickstart

```bash
# Install (requires Python >=3.11 and uv)
make install

# Run tests (network tests skipped by default)
make test

# Lint
make lint

# Download pilot-day data (2026-11-01, four files)
make download

# Verify downloaded files
make verify
```

## Repo layout

```
config/             YAML configuration (data, study parameters, costs)
src/ofi_leadlag/    Package source code
tests/              Pytest suite
data/raw/           Downloaded raw files (not committed)
data/manifests/     File hashes and metadata (committed)
docs/               Decision log
```

## Data policy

Raw data files are excluded from version control via `.gitignore`. Data is sourced from Tardis.dev free first-of-month files. Redistribution terms have not been reviewed; raw files must not be committed or shared.

## AI assistance

TODO(owner): decide disclosure policy
