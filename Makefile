.PHONY: install test lint format download verify figure-h1 prereg-count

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

figure-h1:
	python -m ofi_leadlag h1-sanity

prereg-count:
	python -m ofi_leadlag prereg-count
