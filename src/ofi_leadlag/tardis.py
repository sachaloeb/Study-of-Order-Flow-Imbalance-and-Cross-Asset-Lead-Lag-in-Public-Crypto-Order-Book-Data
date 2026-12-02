"""Download files from Tardis.dev with retries and integrity checks."""

from __future__ import annotations

import gzip
import hashlib
import logging
import time
from pathlib import Path

import requests

from ofi_leadlag import manifest as mf
from ofi_leadlag.config import REPO_ROOT, DataConfig

logger = logging.getLogger(__name__)

MAX_RETRIES = 5
BACKOFF_BASE = 2.0
CHUNK_SIZE = 256 * 1024  # 256 KB


def build_url(base_url: str, exchange: str, data_type: str, date: str, symbol: str) -> str:
    """Build Tardis dataset URL."""
    year, month, day = date.split("-")
    return f"{base_url}/{exchange}/{data_type}/{year}/{month}/{day}/{symbol}.csv.gz"


def local_filename(exchange: str, data_type: str, date: str, symbol: str) -> str:
    """Build local filename: {exchange}_{dataType}_{YYYY-MM-DD}_{SYMBOL}.csv.gz"""
    return f"{exchange}_{data_type}_{date}_{symbol}.csv.gz"


def _extract_md5(resp: requests.Response) -> str | None:
    """Try to get MD5 from response headers."""
    for header in ("x-md5", "x-amz-meta-md5"):
        val = resp.headers.get(header)
        if val:
            return val.lower()
    etag = resp.headers.get("ETag", "").strip('"').lower()
    if len(etag) == 32 and all(c in "0123456789abcdef" for c in etag):
        return etag
    return None


def _is_empty_gzip(path: Path) -> bool:
    """Check if a gzip file is empty (decompresses to zero bytes)."""
    try:
        with gzip.open(path, "rb") as f:
            chunk = f.read(1)
            return len(chunk) == 0
    except (gzip.BadGzipFile, EOFError):
        return True


def download_file(
    url: str,
    dest: Path,
    *,
    session: requests.Session | None = None,
) -> tuple[str, str, str | None, int]:
    """Download url to dest with retries. Returns (sha256, md5_computed, md5_header, size)."""
    session = session or requests.Session()
    part_path = dest.with_suffix(dest.suffix + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)

    last_exc: Exception | None = None
    md5_header: str | None = None

    for attempt in range(MAX_RETRIES):
        sha256_h = hashlib.sha256()
        md5_h = hashlib.md5()
        size = 0

        try:
            resp = session.get(url, stream=True, timeout=120)
            resp.raise_for_status()

            md5_header = _extract_md5(resp)

            with open(part_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
                    f.write(chunk)
                    sha256_h.update(chunk)
                    md5_h.update(chunk)
                    size += len(chunk)

            md5_computed = md5_h.hexdigest()

            # Check MD5 if header present
            if md5_header and md5_computed != md5_header:
                logger.warning(
                    "MD5 mismatch (attempt %d/%d): header=%s computed=%s",
                    attempt + 1, MAX_RETRIES, md5_header, md5_computed,
                )
                part_path.unlink(missing_ok=True)
                last_exc = ValueError(f"MD5 mismatch: {md5_header} != {md5_computed}")
                time.sleep(BACKOFF_BASE ** attempt)
                continue

            # Check for empty gzip
            if size == 0 or _is_empty_gzip(part_path):
                part_path.unlink(missing_ok=True)
                raise ValueError(f"Empty gzip file from {url}")

            # Atomic rename
            part_path.replace(dest)
            return sha256_h.hexdigest(), md5_computed, md5_header, size

        except requests.RequestException as exc:
            last_exc = exc
            part_path.unlink(missing_ok=True)
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status in (401, 403):
                raise
            retry_after = None
            if hasattr(exc, "response") and exc.response is not None:
                retry_after = exc.response.headers.get("Retry-After")
            wait = float(retry_after) if retry_after else BACKOFF_BASE ** attempt
            logger.warning(
                "Attempt %d/%d failed: %s. Retrying in %.1fs",
                attempt + 1, MAX_RETRIES, exc, wait,
            )
            time.sleep(wait)

    raise RuntimeError(f"Failed after {MAX_RETRIES} attempts: {last_exc}") from last_exc


def download_all(cfg: DataConfig, *, force: bool = False) -> None:
    """Download all files for the pilot date."""
    raw_dir = REPO_ROOT / cfg.raw_dir
    manifest_path = REPO_ROOT / cfg.manifest_path
    man = mf.load(manifest_path)
    session = requests.Session()

    for symbol in cfg.symbols:
        for data_type in cfg.data_types:
            fname = local_filename(cfg.exchange, data_type, cfg.pilot_date, symbol)
            rel_path = f"{cfg.raw_dir}/{fname}"
            dest = raw_dir / fname
            url = build_url(cfg.base_url, cfg.exchange, data_type, cfg.pilot_date, symbol)

            # Idempotent: skip if manifest SHA-256 matches on-disk file
            if not force and rel_path in man.get("files", {}):
                existing_sha = man["files"][rel_path].get("sha256")
                if existing_sha and dest.exists():
                    on_disk_sha = hashlib.sha256(dest.read_bytes()).hexdigest()
                    if on_disk_sha == existing_sha:
                        logger.info("Skipping %s (SHA-256 matches manifest)", fname)
                        continue

            logger.info("Downloading %s ...", fname)
            sha256, md5_computed, md5_header, size = download_file(url, dest, session=session)
            logger.info("  -> %d bytes, SHA-256=%s...", size, sha256[:12])

            mf.upsert_file(
                man,
                relative_path=rel_path,
                url=url,
                exchange=cfg.exchange,
                data_type=data_type,
                symbol=symbol,
                date=cfg.pilot_date,
                size_bytes=size,
                sha256=sha256,
                md5_header=md5_header,
                md5_computed=md5_computed,
            )
            mf.save(man, manifest_path)
