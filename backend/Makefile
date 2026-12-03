.PHONY: install dev up down up-full down-full migrate test lint clean setup-gdino run-gdino run-ocr run-worker backup backup-db backup-storage backup-list backup-verify restore restore-dry-run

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

run-ocr:
	@echo "Starting Card OCR Local Microservice on port 8002..."
	$(UVICORN_BIN) ocr_service.server:app --host 0.0.0.0 --port 8002

run-worker:
	@echo "Starting RQ AI Pipeline Worker..."
	$(PYTHON_BIN) -m app.infrastructure.queue.worker

up:
	@echo "Starting AI & Redis Docker containers (Redis :6379 + GDINO :8001 + OCR :8002)..."
	docker compose -f ../docker-compose.dev.yml up -d --build

down:
	@echo "Stopping AI Docker containers..."
	docker compose -f ../docker-compose.dev.yml down

up-full:
	@echo "Starting Full Production Docker Stack (Frontend + Backend + GDINO + OCR)..."
	docker compose -f ../docker-compose.yml up -d --build

down-full:
	@echo "Stopping Full Production Docker Stack..."
	docker compose -f ../docker-compose.yml down

dev:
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

SNAPSHOT ?= latest

backup:
	@echo "Running full Supabase backup (Database + Storage)..."
	$(PYTHON_BIN) scripts/supabase_backup.py backup

backup-db:
	@echo "Running Supabase Database-only backup..."
	$(PYTHON_BIN) scripts/supabase_backup.py backup --db-only

backup-storage:
	@echo "Running Supabase Storage-only backup..."
	$(PYTHON_BIN) scripts/supabase_backup.py backup --storage-only

backup-list:
	$(PYTHON_BIN) scripts/supabase_backup.py list

backup-verify:
	$(PYTHON_BIN) scripts/supabase_backup.py verify --snapshot $(SNAPSHOT)

restore-dry-run:
	$(PYTHON_BIN) scripts/supabase_backup.py restore --snapshot $(SNAPSHOT) --dry-run

restore:
	$(PYTHON_BIN) scripts/supabase_backup.py restore --snapshot $(SNAPSHOT)
