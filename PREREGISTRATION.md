# Pre-registration: Order-Flow Imbalance and Cross-Asset Lead-Lag in Crypto Order Books

**Version v0 — DRAFT — NOT FROZEN**

Date: 2026-12-02

Becomes binding only when the owner freezes it with git tag `prereg-v1` (target: Sunday 2026-12-20).

### Changes since v0

(none)

---

## 1. Question and scope

This study asks whether order-flow imbalance (OFI) explains contemporaneous mid-price changes in crypto perpetual futures, whether own-asset OFI predicts future returns out of sample, and whether cross-asset information from a leader instrument (BTCUSDT) adds incremental predictive power for a lagger (ETHUSDT). The economic viability of acting on any detected signal is tested under realistic transaction costs.

## 2. Data, instruments, time axis

- **Source:** Tardis.dev free first-of-month order-book data (types: `quotes`, `trades`).
- **Exchange:** Binance USDⓈ-M perpetual futures (`binance-futures`).
- **Instruments:** BTCUSDT (leader), ETHUSDT (lagger).
- **Time axis:** `local_timestamp` only (int64 microseconds UTC, as recorded by the Tardis collector). No float timestamps, no naive datetimes, no local timezone.

## 3. Splits

Generated from `config/study.yaml`:

**Development (42 days):** 2023-01-01, 2023-02-01, 2023-03-01, 2023-04-01, 2023-05-01, 2023-06-01, 2023-07-01, 2023-08-01, 2023-09-01, 2023-10-01, 2023-11-01, 2023-12-01, 2024-01-01, 2024-02-01, 2024-03-01, 2024-04-01, 2024-05-01, 2024-06-01, 2024-07-01, 2024-08-01, 2024-09-01, 2024-10-01, 2024-11-01, 2024-12-01, 2025-01-01, 2025-02-01, 2025-03-01, 2025-04-01, 2025-05-01, 2025-06-01, 2025-07-01, 2025-08-01, 2025-09-01, 2025-10-01, 2025-11-01, 2025-12-01, 2026-01-01, 2026-02-01, 2026-03-01, 2026-04-01, 2026-05-01, 2026-06-01.

**Holdout A — past, unseen (5 days):** 2026-07-01, 2026-08-01, 2026-09-01, 2026-10-01, 2026-11-01. Downloaded hash-only; never parsed or plotted before the one-shot holdout run.

**Holdout B — true future (3 days):** 2026-12-01, 2027-01-01, 2027-02-01.

**Exclusion rule (pre-declared):** Any day with a gap of more than 60 seconds in either instrument's quotes file, or exchange-wide outages. Every exclusion is logged with its reason.

**Disclosure:** The pipeline sanity figure uses development day 2026-06-01 (data seen before the freeze); no parameter in this document was tuned on it. Milestone 0's structural verification parsed 2026-11-01 (holdout A) and recorded structural counts only (row counts, max timestamp gap, crossed/locked quotes, NaN counts, timestamp ordering, non-positive prices/amounts). No returns, spreads, mid prices, OFI, or any signal-related statistic were computed on holdout A files. See `docs/DECISIONS.md` D-001 for details.

## 4. Research questions and hypotheses

### RQ1: Does the contemporaneous OFI relation replicate on crypto perpetuals?

- **H1a:** Over 1–10 s intervals, the mid-price change regressed on contemporaneous best-level OFI has a positive slope and out-of-sample R² > 0 on every holdout day. Replication of Cont, Kukanov and Stoikov (2014). Status: a replication, not a discovery; it validates the pipeline; if it fails, suspect a bug first.
- **H1b:** Across intraday buckets, the estimated slope is negatively correlated with average top-of-book depth.

### RQ2: Does own-asset order flow predict future own-asset mid returns out of sample?

- **H2:** Lagged own-asset features (OFI, queue imbalance, micro-price minus mid) give out-of-sample correlation with the forward mid return above 0.03 at h = 1 s and 5 s. Predictive power decays monotonically with horizon. The 0.03 threshold is inherited from the author's earlier synthetic-data design.

### RQ3 (primary): Does the leader add incremental predictive information for the lagger?

- **H3a:** Hayashi-Yoshida cross-covariance between leader and lagger mid-price returns over a lag grid (−2 s to +2 s, 10 ms steps) peaks at a strictly positive lag (leader first). The sign must be stable across at least 75% of development days.
- **H3b:** Adding lagged leader features (leader OFI and leader returns) to the own-asset model raises out-of-sample R² for the lagger's forward return at h ≤ 5 s. Paired day-level comparison, Holm-corrected p < 0.05 across all pre-registered (horizon × feature-set) comparisons. Prior: small, fast-decaying effect (Cont, Cucuringu, Zhang, 2023).
- **H3c:** The incremental gain shrinks when a latency of 50, 100, or 250 ms is imposed between feature observation and the start of the forecast horizon.

### RQ4: Is the predictability economically usable, and by whom?

- **H4a (expected null for takers):** A taker rule that crosses the spread when |forecast| exceeds the half-spread plus fees has non-positive mean P&L per trade on the holdout after costs. Prior: Huth and Abergel (2012).
- **H4b (optional extension, outside the pre-registered count):** In a simulator, a passive quoter that skews quotes with the lagger forecast has better 1 s and 5 s markouts per fill than the same quoter without the signal, at equal fill counts within ±10%.

**Decision rule:** A hypothesis is "supported" only if it passes on the development walk-forward AND on the untouched holdout. Pass on one and fail on the other = "not supported (unstable)."

## 5. Features, targets, model ladder

**Target:** Lagger mid-price log-return over horizon h, measured from t + latency to t + latency + h. Only data with `local_timestamp` ≤ t is used.

**Features:** Best-level OFI over trailing windows (100 ms, 1 s, 5 s); multi-level OFI (top 5 levels); queue imbalance; micro-price minus mid; leader returns and leader OFI at lags 0–2 s; spread; depth.

**Model ladder:**

0. Zero forecast
1. Own lagger return (AR)
2. Own OFI + queue imbalance + micro-price (OLS/ridge)
3. Model 2 + leader features (ridge)
4. Optional gradient-boosted trees
5. Optional small sequence model, only if 3 beats 2 robustly

## 6. Evaluation protocol

**Walk-forward:** By day, train on the previous k = 6 development days, test on the next, roll. Ridge lambda chosen by inner walk-forward on training days only. Purge training samples whose label window overlaps the test day's start by up to h + latency.

**Metrics:** OOS R² against the zero forecast; Pearson and Spearman OOS correlation; hit rate on non-zero moves; economic metrics. Classification accuracy alone is never reported. Day-level paired differences (model 3 minus model 2) with sign test and t-test on daily OOS R²; Newey-West standard errors for any pooled intraday regression.

**Multiple-testing policy:** Every test run is logged in a test registry (created later). Holm correction applies to the pre-registered family; Benjamini-Hochberg to the exploratory family, reported separately and labelled exploratory. Every reported strategy Sharpe also gets a deflated Sharpe ratio (Bailey and Lopez de Prado, 2014) with the number of trials taken from the registry.

**Economic test:** Pay the observed half-spread at decision time plus a taker fee of F bps (default 5 bps; secondary source, UNVERIFIED — confirm on the exchange before the holdout run and record in `config/costs.yaml`). Latencies: 0 / 50 / 100 / 250 ms. No market impact beyond the spread at unit size. No queue priority for passive orders in the empirical part.

**Leakage checks (unit-tested):**

1. Feature timestamps < label start for every row
2. Label-shuffle test: OOS R² near 0 within its null band
3. Planted-signal test recovering a known 3-second lead-lag
4. Time-reversal test shows no symmetric edge
5. Exchange timestamp vs local_timestamp sensitivity run

**Ablations:** Remove leader features; best-level vs multi-level OFI; with and without micro-price; latency sweep; horizon sweep; high vs low realised-volatility regime; optional causal-SSA-denoised target.

## 7. Provisional test count

PROVISIONAL — counting rules may change before the freeze.

| ID | Hypothesis | Instrument | Horizon | Variant | Decision rule | Family | Statistic |
|---|---|---|---|---|---|---|---|
| T001 | H1a | BTCUSDT | 1s | - | slope > 0 and OOS R² > 0 | OPEN(owner) | OPEN(owner) |
| T002 | H1a | BTCUSDT | 5s | - | slope > 0 and OOS R² > 0 | OPEN(owner) | OPEN(owner) |
| T003 | H1a | BTCUSDT | 10s | - | slope > 0 and OOS R² > 0 | OPEN(owner) | OPEN(owner) |
| T004 | H1a | ETHUSDT | 1s | - | slope > 0 and OOS R² > 0 | OPEN(owner) | OPEN(owner) |
| T005 | H1a | ETHUSDT | 5s | - | slope > 0 and OOS R² > 0 | OPEN(owner) | OPEN(owner) |
| T006 | H1a | ETHUSDT | 10s | - | slope > 0 and OOS R² > 0 | OPEN(owner) | OPEN(owner) |
| T007 | H1b | BTCUSDT | 1-10s | - | negative correlation slope vs depth | OPEN(owner) | OPEN(owner) |
| T008 | H1b | ETHUSDT | 1-10s | - | negative correlation slope vs depth | OPEN(owner) | OPEN(owner) |
| T009 | H2 | BTCUSDT | 1s | corr-threshold | OOS corr > 0.03 | OPEN(owner) | OPEN(owner) |
| T010 | H2 | BTCUSDT | 5s | corr-threshold | OOS corr > 0.03 | OPEN(owner) | OPEN(owner) |
| T011 | H2 | ETHUSDT | 1s | corr-threshold | OOS corr > 0.03 | OPEN(owner) | OPEN(owner) |
| T012 | H2 | ETHUSDT | 5s | corr-threshold | OOS corr > 0.03 | OPEN(owner) | OPEN(owner) |
| T013 | H2 | BTCUSDT | 1-5s | monotone-decay | corr monotonically decreasing with horizon | OPEN(owner) | OPEN(owner) |
| T014 | H2 | ETHUSDT | 1-5s | monotone-decay | corr monotonically decreasing with horizon | OPEN(owner) | OPEN(owner) |
| T015 | H3a | BTCUSDT->ETHUSDT | - | - | HY peak at positive lag, stable >= 75% of dev days | OPEN(owner) | OPEN(owner) |
| T016 | H3b | ETHUSDT | 1s | model3 vs model2 | paired day-level, Holm-corrected p < 0.05 | Holm | OPEN(owner) |
| T017 | H3b | ETHUSDT | 5s | model3 vs model2 | paired day-level, Holm-corrected p < 0.05 | Holm | OPEN(owner) |
| T018 | H3c | ETHUSDT | 1s | latency=50ms | incremental gain shrinks with latency | OPEN(owner) | OPEN(owner) |
| T019 | H3c | ETHUSDT | 5s | latency=50ms | incremental gain shrinks with latency | OPEN(owner) | OPEN(owner) |
| T020 | H3c | ETHUSDT | 1s | latency=100ms | incremental gain shrinks with latency | OPEN(owner) | OPEN(owner) |
| T021 | H3c | ETHUSDT | 5s | latency=100ms | incremental gain shrinks with latency | OPEN(owner) | OPEN(owner) |
| T022 | H3c | ETHUSDT | 1s | latency=250ms | incremental gain shrinks with latency | OPEN(owner) | OPEN(owner) |
| T023 | H3c | ETHUSDT | 5s | latency=250ms | incremental gain shrinks with latency | OPEN(owner) | OPEN(owner) |
| T024 | H4a | ETHUSDT | - | latency=0ms | mean P&L per trade <= 0 after costs | OPEN(owner) | OPEN(owner) |
| T025 | H4a | ETHUSDT | - | latency=50ms | mean P&L per trade <= 0 after costs | OPEN(owner) | OPEN(owner) |
| T026 | H4a | ETHUSDT | - | latency=100ms | mean P&L per trade <= 0 after costs | OPEN(owner) | OPEN(owner) |
| T027 | H4a | ETHUSDT | - | latency=250ms | mean P&L per trade <= 0 after costs | OPEN(owner) | OPEN(owner) |

Total pre-registered tests: 27

H4b is excluded (optional extension, conditional, not counted).

## 8. Deviation policy

After the freeze (`prereg-v1` tag), only logged bug fixes are permitted. Any change to hypotheses, decision rules, splits, features, or the model ladder requires a new version and is reported as a deviation with before/after numbers.

## 9. Known limitations

- First-of-month sampling is non-random (weekends, holidays). Report day-of-week and holiday flags; sensitivity analysis excluding 1 January.
- `local_timestamp` includes the collector's network latency.
- No queue position or order IDs on L2 data.
- Tardis redistribution terms are unreviewed; publish only code and derived statistics.
- Results do not transfer automatically to other markets.
- Hayashi-Yoshida is biased downward under microstructure noise; compare with grid-based estimates (Epps, 1979; Hayashi and Yoshida, 2005).
- Tardis `quotes` does emit size-only updates at the best level (confirmed on 2026-06-01: ~96% of rows are size-only for both instruments). The same-price size-change terms of OFI are therefore well-populated.

## 10. Pre-freeze checklist (owner)

- [ ] Confirm the taker fee on Binance and update `config/costs.yaml`
- [ ] Confirm or edit the test enumeration and the Holm family assignments
- [ ] Decide the AI-assistance disclosure policy in README
- [ ] Decide whether holdout B ends at 2027-02-01
- [ ] Check the Tardis terms before publishing any derived data
- [ ] Create the tag `prereg-v1`

## 11. References

- Bailey, D. H. and Lopez de Prado, M. (2014). The deflated Sharpe ratio: correcting for selection bias, backtest overfitting, and non-normality. *Journal of Portfolio Management*, 40(5):94–107.
- Cont, R., Cucuringu, M. and Zhang, C. (2023). Cross-impact of order flow imbalance in equity markets. *Quantitative Finance*, 23(10):1373–1393.
- Cont, R., Kukanov, A. and Stoikov, S. (2014). The price impact of order book events. *Journal of Financial Econometrics*, 12(1):47–88.
- Epps, T. W. (1979). Comovements in stock prices in the very short run. *Journal of the American Statistical Association*, 74(366):291–298.
- Hayashi, T. and Yoshida, N. (2005). On covariance estimation of non-synchronously observed diffusion processes. *Bernoulli*, 11(2):359–379.
- Huth, N. and Abergel, F. (2012). The times change: multivariate subordination. Implications for market microstructure and option pricing. arXiv:1111.7103.
