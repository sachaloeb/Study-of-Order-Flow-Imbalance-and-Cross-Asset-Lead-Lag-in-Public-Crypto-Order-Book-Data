"""Enumerate pre-registered tests from config."""

from __future__ import annotations

from dataclasses import dataclass

from ofi_leadlag.config import StudyConfig


@dataclass
class TestEntry:
    id: str
    hypothesis: str
    instrument: str
    horizon: str
    variant: str
    decision_rule: str
    family: str
    test_statistic: str


def enumerate_tests(cfg: StudyConfig) -> list[TestEntry]:
    """Generate the list of pre-registered tests from study config."""
    tests: list[TestEntry] = []
    instruments = [cfg.leader, cfg.lagger]
    n = 0

    # H1a: instruments x horizons {1,5,10} = 6
    for inst in instruments:
        for h in [1, 5, 10]:
            if h not in cfg.horizons_s:
                continue
            n += 1
            tests.append(TestEntry(
                id=f"T{n:03d}",
                hypothesis="H1a",
                instrument=inst,
                horizon=f"{h}s",
                variant="-",
                decision_rule="slope > 0 and OOS R² > 0",
                family="OPEN(owner)",
                test_statistic="OPEN(owner)",
            ))

    # H1b: one per instrument = 2
    for inst in instruments:
        n += 1
        tests.append(TestEntry(
            id=f"T{n:03d}",
            hypothesis="H1b",
            instrument=inst,
            horizon="1-10s",
            variant="-",
            decision_rule="negative correlation slope vs depth",
            family="OPEN(owner)",
            test_statistic="OPEN(owner)",
        ))

    # H2 corr-threshold: instruments x horizons {1,5} = 4
    for inst in instruments:
        for h in [1, 5]:
            n += 1
            tests.append(TestEntry(
                id=f"T{n:03d}",
                hypothesis="H2",
                instrument=inst,
                horizon=f"{h}s",
                variant="corr-threshold",
                decision_rule="OOS corr > 0.03",
                family="OPEN(owner)",
                test_statistic="OPEN(owner)",
            ))

    # H2 monotone-decay: one per instrument = 2
    for inst in instruments:
        n += 1
        tests.append(TestEntry(
            id=f"T{n:03d}",
            hypothesis="H2",
            instrument=inst,
            horizon="1-5s",
            variant="monotone-decay",
            decision_rule="corr monotonically decreasing with horizon",
            family="OPEN(owner)",
            test_statistic="OPEN(owner)",
        ))

    # H3a: 1
    n += 1
    tests.append(TestEntry(
        id=f"T{n:03d}",
        hypothesis="H3a",
        instrument=f"{cfg.leader}->{cfg.lagger}",
        horizon="-",
        variant="-",
        decision_rule="HY peak at positive lag, stable >= 75% of dev days",
        family="OPEN(owner)",
        test_statistic="OPEN(owner)",
    ))

    # H3b: horizons {1,5} x 1 comparison = 2
    for h in [1, 5]:
        n += 1
        tests.append(TestEntry(
            id=f"T{n:03d}",
            hypothesis="H3b",
            instrument=cfg.lagger,
            horizon=f"{h}s",
            variant="model3 vs model2",
            decision_rule="paired day-level, Holm-corrected p < 0.05",
            family="Holm",
            test_statistic="OPEN(owner)",
        ))

    # H3c: latencies {50,100,250} x horizons {1,5} = 6
    for lat in [50, 100, 250]:
        for h in [1, 5]:
            n += 1
            tests.append(TestEntry(
                id=f"T{n:03d}",
                hypothesis="H3c",
                instrument=cfg.lagger,
                horizon=f"{h}s",
                variant=f"latency={lat}ms",
                decision_rule="incremental gain shrinks with latency",
                family="OPEN(owner)",
                test_statistic="OPEN(owner)",
            ))

    # H4a: latencies {0,50,100,250} = 4
    for lat in [0, 50, 100, 250]:
        n += 1
        tests.append(TestEntry(
            id=f"T{n:03d}",
            hypothesis="H4a",
            instrument=cfg.lagger,
            horizon="-",
            variant=f"latency={lat}ms",
            decision_rule="mean P&L per trade <= 0 after costs",
            family="OPEN(owner)",
            test_statistic="OPEN(owner)",
        ))

    return tests


def print_table(tests: list[TestEntry]) -> None:
    """Print the test table as Markdown."""
    print(
        "| ID | Hypothesis | Instrument | Horizon "
        "| Variant | Decision rule | Family | Statistic |"
    )
    print("|---|---|---|---|---|---|---|---|")
    for t in tests:
        print(
            f"| {t.id} | {t.hypothesis} | {t.instrument} | {t.horizon} "
            f"| {t.variant} | {t.decision_rule} | {t.family} | {t.test_statistic} |"
        )
    print()
    print(f"Total pre-registered tests: {len(tests)}")
    print()
    print("H4b is excluded (optional extension, conditional, not counted).")
