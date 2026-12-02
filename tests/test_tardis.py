"""Offline tests for the Tardis downloader using a local HTTP server."""

from __future__ import annotations

import gzip
import hashlib
import http.server
import json
import threading
from pathlib import Path
from typing import Any

import pytest

from ofi_leadlag.tardis import build_url, download_file, local_filename

# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------

def _make_gz(content: bytes) -> bytes:
    """Compress bytes with gzip."""
    return gzip.compress(content)


def _md5(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


class _Handler(http.server.BaseHTTPRequestHandler):
    """Test HTTP handler with configurable responses."""

    # Class-level config set before server starts
    responses: dict[str, Any] = {}

    def do_GET(self) -> None:
        path = self.path
        if path not in self.responses:
            self.send_error(404)
            return

        entry = self.responses[path]

        # Support fail-then-succeed pattern
        if "fail_count" in entry and entry["fail_count"] > 0:
            entry["fail_count"] -= 1
            self.send_error(entry.get("fail_code", 500))
            return

        self.send_response(200)
        body = entry["body"]
        if "md5" in entry:
            self.send_header("x-md5", entry["md5"])
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        pass  # silence logs


@pytest.fixture()
def http_server():
    """Start a local HTTP server for testing."""
    _Handler.responses = {}
    server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}", _Handler
    server.shutdown()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestBuildUrl:
    def test_basic(self) -> None:
        url = build_url(
            "https://datasets.tardis.dev/v1", "binance-futures",
            "trades", "2026-11-01", "BTCUSDT",
        )
        expected = "https://datasets.tardis.dev/v1/binance-futures/trades/2026/11/01/BTCUSDT.csv.gz"
        assert url == expected

    def test_local_filename(self) -> None:
        name = local_filename("binance-futures", "trades", "2026-11-01", "BTCUSDT")
        assert name == "binance-futures_trades_2026-11-01_BTCUSDT.csv.gz"


class TestDownloadFile:
    def test_success(self, http_server: tuple, tmp_path: Path) -> None:
        base_url, handler = http_server
        csv_data = b"exchange,symbol\nbinance-futures,BTCUSDT\n"
        gz_data = _make_gz(csv_data)
        md5 = _md5(gz_data)
        handler.responses["/test.csv.gz"] = {"body": gz_data, "md5": md5}

        dest = tmp_path / "test.csv.gz"
        sha256, md5_computed, md5_header, size = download_file(f"{base_url}/test.csv.gz", dest)

        assert dest.exists()
        assert size == len(gz_data)
        assert md5_header == md5
        assert md5_computed == md5
        assert sha256 == hashlib.sha256(gz_data).hexdigest()

    def test_500_then_success(self, http_server: tuple, tmp_path: Path) -> None:
        base_url, handler = http_server
        csv_data = b"col1\nval1\n"
        gz_data = _make_gz(csv_data)
        handler.responses["/retry.csv.gz"] = {
            "body": gz_data,
            "fail_count": 2,
            "fail_code": 500,
        }

        dest = tmp_path / "retry.csv.gz"
        sha256, md5_computed, md5_header, size = download_file(f"{base_url}/retry.csv.gz", dest)
        assert dest.exists()
        assert size == len(gz_data)

    def test_md5_mismatch(self, http_server: tuple, tmp_path: Path) -> None:
        base_url, handler = http_server
        gz_data = _make_gz(b"data\n")
        handler.responses["/bad_md5.csv.gz"] = {
            "body": gz_data,
            "md5": "0" * 32,  # wrong MD5
        }

        dest = tmp_path / "bad_md5.csv.gz"
        with pytest.raises(RuntimeError, match="Failed after"):
            download_file(f"{base_url}/bad_md5.csv.gz", dest)
        assert not dest.exists()

    def test_empty_gzip(self, http_server: tuple, tmp_path: Path) -> None:
        base_url, handler = http_server
        empty_gz = gzip.compress(b"")
        handler.responses["/empty.csv.gz"] = {"body": empty_gz}

        dest = tmp_path / "empty.csv.gz"
        with pytest.raises(ValueError, match="Empty gzip"):
            download_file(f"{base_url}/empty.csv.gz", dest)

    def test_part_file_cleaned_on_failure(self, http_server: tuple, tmp_path: Path) -> None:
        base_url, handler = http_server
        handler.responses["/fail.csv.gz"] = {
            "body": b"",
            "fail_count": 10,
            "fail_code": 500,
        }

        dest = tmp_path / "fail.csv.gz"
        part_path = dest.with_suffix(".gz.part")
        with pytest.raises(RuntimeError):
            download_file(f"{base_url}/fail.csv.gz", dest)
        assert not part_path.exists()
        assert not dest.exists()


class TestManifest:
    def test_roundtrip(self, tmp_path: Path) -> None:
        from ofi_leadlag import manifest as mf

        path = tmp_path / "manifest.json"
        man = mf.load(path)
        assert man["schema_version"] == 1

        mf.upsert_file(
            man,
            relative_path="data/raw/test.csv.gz",
            url="http://example.com/test.csv.gz",
            exchange="binance-futures",
            data_type="trades",
            symbol="BTCUSDT",
            date="2026-11-01",
            size_bytes=1000,
            sha256="abc123",
            md5_header="def456",
            md5_computed="def456",
        )
        mf.save(man, path)

        loaded = mf.load(path)
        assert "data/raw/test.csv.gz" in loaded["files"]
        entry = loaded["files"]["data/raw/test.csv.gz"]
        assert entry["sha256"] == "abc123"
        assert entry["role"] == "pilot"

        # Verify JSON is sorted
        raw = json.loads(path.read_text())
        keys = list(raw.keys())
        assert keys == sorted(keys)
