.PHONY: setup lint format check test run clean

setup:
	uv sync

format:
	uv run ruff format src tests
	uv run ruff check --fix src tests

lint:
	uv run ruff check src tests
	uv run ruff format --check src tests
	uv run mypy src

test:
	uv run pytest -v

check: lint test

run:
	uv run python -m pula_etl.pipeline