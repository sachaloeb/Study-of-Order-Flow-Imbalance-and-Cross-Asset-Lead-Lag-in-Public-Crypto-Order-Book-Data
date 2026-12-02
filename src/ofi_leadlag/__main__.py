"""CLI entry point: python -m ofi_leadlag {download,verify}."""

from __future__ import annotations

import argparse
import logging
import sys

from ofi_leadlag.config import DataConfig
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

    args = parser.parse_args()
    cfg = DataConfig.load()

    if args.command == "download":
        download_all(cfg, force=args.force)
    elif args.command == "verify":
        ok = verify_all(cfg)
        if not ok:
            sys.exit(1)


if __name__ == "__main__":
    main()
