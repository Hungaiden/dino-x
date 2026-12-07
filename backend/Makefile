.PHONY: install dev up down up-full down-full migrate test test-db-up test-db-down test-integration test-all lint format clean setup-gdino run-gdino run-ocr run-worker backup backup-db backup-storage backup-list backup-verify restore restore-dry-run

# Tu dong nhan dien duong dan venv tren Windows vs POSIX
ifeq ($(OS),Windows_NT)
VENV_BIN_DIR := .venv/Scripts
GDINO_BIN_DIR := .venv-gdino/Scripts
EXE := .exe
else
VENV_BIN_DIR := .venv/bin
GDINO_BIN_DIR := .venv-gdino/bin
EXE :=
endif

PYTHON_BIN = $(VENV_BIN_DIR)/python$(EXE)
UVICORN_BIN = $(VENV_BIN_DIR)/uvicorn$(EXE)
ALEMBIC_BIN = $(VENV_BIN_DIR)/alembic$(EXE)
RUFF_BIN = $(VENV_BIN_DIR)/ruff$(EXE)
PYTEST_BIN = $(VENV_BIN_DIR)/pytest$(EXE)
GDINO_UVICORN_BIN = $(GDINO_BIN_DIR)/uvicorn$(EXE)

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

TEST_DATABASE_URL ?= postgresql+psycopg://postgres:postgres@127.0.0.1:5439/timlai_test
TEST_REDIS_URL ?= redis://127.0.0.1:6389/0

test:
	@echo "Running unit tests (excluding integration)..."
	$(PYTEST_BIN) tests/ -m "not integration"

test-db-up:
	@echo "Starting isolated test PostgreSQL (PostGIS + pgvector) and Redis..."
	docker compose -f ../docker-compose.test.yml up -d --build --wait

test-db-down:
	@echo "Stopping isolated test PostgreSQL and Redis..."
	docker compose -f ../docker-compose.test.yml down -v

test-integration:
	@echo "Running integration tests against $(TEST_DATABASE_URL)..."
	TEST_DATABASE_URL="$(TEST_DATABASE_URL)" DATABASE_URL="$(TEST_DATABASE_URL)" TEST_REDIS_URL="$(TEST_REDIS_URL)" REDIS_URL="$(TEST_REDIS_URL)" QUEUE_BACKEND=redis $(PYTEST_BIN) tests/integration/ -m integration

test-all:
	@echo "Running unit and integration tests..."
	TEST_DATABASE_URL="$(TEST_DATABASE_URL)" DATABASE_URL="$(TEST_DATABASE_URL)" TEST_REDIS_URL="$(TEST_REDIS_URL)" REDIS_URL="$(TEST_REDIS_URL)" QUEUE_BACKEND=redis $(PYTEST_BIN) tests/

lint:
	@echo "Running linter and format check (check-only)..."
	$(RUFF_BIN) check app/ tests/
	$(RUFF_BIN) format --check app/

format:
	@echo "Auto-formatting Python sources..."
	$(RUFF_BIN) format app/ tests/

clean:
	@echo "Cleaning up __pycache__ and .ruff_cache..."
	$(PYTHON_BIN) -c "import pathlib, shutil; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('.').rglob('__pycache__')]; shutil.rmtree('.ruff_cache', ignore_errors=True)"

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
	@echo "Running Supabase restore dry-run for snapshot $(SNAPSHOT)..."
	$(PYTHON_BIN) scripts/supabase_backup.py restore --snapshot $(SNAPSHOT) --dry-run

restore:
	@echo "Restoring Supabase from snapshot $(SNAPSHOT)..."
	$(PYTHON_BIN) scripts/supabase_backup.py restore --snapshot $(SNAPSHOT)
