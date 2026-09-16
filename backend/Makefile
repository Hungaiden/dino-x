.PHONY: install dev up down migrate test lint clean

# Các biến môi trường cơ bản
PYTHON_BIN = .venv/bin/python
UVICORN_BIN = .venv/bin/uvicorn
ALEMBIC_BIN = .venv/bin/alembic
RUFF_BIN = .venv/bin/ruff
PYTEST_BIN = .venv/bin/pytest

install:
	@echo "Installing dependencies using uv..."
	uv venv
	uv pip install -e .[dev]

up:
	@echo "Starting Docker containers (MinIO)..."
	docker compose up -d

down:
	@echo "Stopping Docker containers..."
	docker compose down

dev: up
	@echo "Starting FastAPI Development Server..."
	$(UVICORN_BIN) app.main:app --reload --host 0.0.0.0 --port 8000

migrate:
	@echo "Running database migrations..."
	$(ALEMBIC_BIN) upgrade head

test:
	@echo "Running tests..."
	$(PYTEST_BIN) tests/

lint:
	@echo "Running linter..."
	$(RUFF_BIN) check app/
	$(RUFF_BIN) format app/

clean:
	@echo "Cleaning up __pycache__ and .ruff_cache..."
	find . -type d -name "__pycache__" -exec rm -rf {} +
	rm -rf .ruff_cache
