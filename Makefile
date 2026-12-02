.PHONY: install test lint format download verify

install:
	uv pip install -e ".[dev]"

test:
	python -m pytest

lint:
	ruff check src/ tests/

format:
	ruff format src/ tests/

download:
	python -m ofi_leadlag download

verify:
	python -m ofi_leadlag verify
