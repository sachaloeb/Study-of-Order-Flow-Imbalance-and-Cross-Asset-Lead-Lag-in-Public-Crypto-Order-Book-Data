"""CLI entry point: python -m ofi_leadlag {download,verify,h1-sanity,prereg-count}."""

from __future__ import annotations

import argparse
import logging
import sys

from ofi_leadlag.config import DataConfig, StudyConfig
from ofi_leadlag.tardis import download_all
from ofi_leadlag.verify import verify_all


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )

    parser = argparse.ArgumentParser(prog="ofi_leadlag")
    sub = parser.add_subparsers(dest="command", required=True)

    dl = sub.add_parser("download", help="Download pilot-day files from Tardis")
    dl.add_argument("--force", action="store_true", help="Re-download even if manifest matches")

    sub.add_parser("verify", help="Verify downloaded files against manifest and schema")
    sub.add_parser("h1-sanity", help="Run H1 sanity check and generate figure")
    sub.add_parser("prereg-count", help="Print pre-registered test count table")

    args = parser.parse_args()
    cfg = DataConfig.load()

    if args.command == "download":
        download_all(cfg, force=args.force)
    elif args.command == "verify":
        ok = verify_all(cfg)
        if not ok:
            sys.exit(1)
    elif args.command == "h1-sanity":
        from ofi_leadlag.h1_sanity import make_figure, run_sanity_check
        study = StudyConfig.load()
        results = run_sanity_check(cfg, study)
        make_figure(results)
    elif args.command == "prereg-count":
        from ofi_leadlag.prereg import enumerate_tests, print_table
        study = StudyConfig.load()
        tests = enumerate_tests(study)
        print_table(tests)


if __name__ == "__main__":
    main()
