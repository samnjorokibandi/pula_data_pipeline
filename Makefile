.PHONY: help setup format lint test check run all clean

help:
	@echo "Available commands:"
	@echo "  make setup   - Install dependencies via uv using prebuilt wheels"
	@echo "  make format  - Auto-format and fix lint issues in main.py, src, and tests"
	@echo "  make lint    - Run Ruff linter, format check, and Mypy static type checks"
	@echo "  make test    - Execute Pytest suite"
	@echo "  make check   - Run lint and test together"
	@echo "  make run     - Execute the full end-to-end ETL & geospatial pipeline"
	@echo "  make all     - Run check (lint + test) followed by the full pipeline"
	@echo "  make clean   - Remove Python/tool caches"

setup:
	uv sync

format:
	uv run ruff format main.py src tests
	uv run ruff check --fix main.py src tests

lint:
	uv run ruff check main.py src tests
	uv run ruff format --check main.py src tests
	uv run mypy src

test:
	uv run pytest -v

check: lint test

run:
	uv run python main.py

all: check run

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache
	find . -type d -name "__pycache__" -exec rm -rf {} +