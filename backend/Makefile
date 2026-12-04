.PHONY: install dev up down up-full down-full migrate test lint format clean setup-gdino run-gdino run-ocr run-worker backup backup-db backup-storage backup-list backup-verify restore restore-dry-run

# Tự động nhận diện đường dẫn .venv trên Windows (.venv/Scripts) và Linux/macOS (.venv/bin)
ifeq ($(OS),Windows_NT)
  VENV_BIN = .venv/Scripts
  GDINO_VENV_BIN = .venv-gdino/Scripts
  EXE_EXT = .exe
else
  VENV_BIN = .venv/bin
  GDINO_VENV_BIN = .venv-gdino/bin
  EXE_EXT =
endif

PYTHON_BIN = $(VENV_BIN)/python$(EXE_EXT)
UVICORN_BIN = $(VENV_BIN)/uvicorn$(EXE_EXT)
ALEMBIC_BIN = $(VENV_BIN)/alembic$(EXE_EXT)
RUFF_BIN = $(VENV_BIN)/ruff$(EXE_EXT)
PYTEST_BIN = $(VENV_BIN)/pytest$(EXE_EXT)
GDINO_UVICORN_BIN = $(GDINO_VENV_BIN)/uvicorn$(EXE_EXT)

install:
	@echo "Installing dependencies using uv..."
	uv sync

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
	@echo "Starting Full Production Docker Stack (Frontend + Backend + Worker + Redis + GDINO + OCR)..."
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
	@echo "Running linter (read-only check)..."
	$(RUFF_BIN) check app/ tests/ ocr_service/ gdino_service/
	$(RUFF_BIN) format --check app/

format:
	@echo "Formatting code with ruff..."
	$(RUFF_BIN) format app/ tests/ ocr_service/ gdino_service/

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
	@echo "Listing Supabase backups..."
	$(PYTHON_BIN) scripts/supabase_backup.py list

backup-verify:
	@echo "Verifying Supabase backup snapshot $(SNAPSHOT)..."
	$(PYTHON_BIN) scripts/supabase_backup.py verify --snapshot $(SNAPSHOT)

restore-dry-run:
	@echo "Running restore dry-run for snapshot $(SNAPSHOT)..."
	$(PYTHON_BIN) scripts/supabase_backup.py restore --snapshot $(SNAPSHOT) --dry-run

restore:
	@echo "Restoring Supabase snapshot $(SNAPSHOT)..."
	$(PYTHON_BIN) scripts/supabase_backup.py restore --snapshot $(SNAPSHOT)
