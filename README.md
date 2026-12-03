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

# Download pilot-day data (four files)
make download

# Verify downloaded files
make verify

# Run H1 sanity check and generate figure
make figure-h1

# Print pre-registered test count table
make prereg-count
```

## Repo layout

```
config/             YAML configuration (data, study parameters, costs, sanity check)
src/ofi_leadlag/    Package source code
tests/              Pytest suite
data/raw/           Downloaded raw files (not committed)
data/interim/       Cached intermediate files (not committed)
data/manifests/     File hashes and metadata (committed)
reports/figures/    Generated figures and sidecar JSON (committed)
docs/               Decision log
```

## Data policy

Raw data files and derived row-level data are excluded from version control via `.gitignore`. Data is sourced from Tardis.dev free first-of-month files. Redistribution terms have not been reviewed; raw files must not be committed or shared. Only derived summary statistics and figures are committed.

## AI assistance

TODO(owner): decide disclosure policy
