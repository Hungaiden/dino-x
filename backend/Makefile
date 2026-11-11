.PHONY: install dev up down migrate test lint clean setup-gdino run-gdino

# Các biến môi trường cơ bản
PYTHON_BIN = .venv/bin/python
UVICORN_BIN = .venv/bin/uvicorn
ALEMBIC_BIN = .venv/bin/alembic
RUFF_BIN = .venv/bin/ruff
PYTEST_BIN = .venv/bin/pytest
GDINO_UVICORN_BIN = .venv-gdino/bin/uvicorn

install:
	@echo "Installing dependencies using uv..."
	uv venv
	uv pip install -e .[dev]

setup-gdino:
	@echo "Setting up Grounding DINO MMDetection environment (.venv-gdino)..."
	bash gdino_service/setup_env.sh

run-gdino:
	@echo "Starting Grounding DINO Local Microservice on port 8001..."
	MPLBACKEND=Agg $(GDINO_UVICORN_BIN) gdino_service.server:app --host 0.0.0.0 --port 8001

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
