@AGENTS.md

# Dino-X (Lost & Found AI System)

Xem hướng dẫn chi tiết tại [AGENTS.md](AGENTS.md).

## Quick Start Commands
```bash
./start_all.sh   # Khởi động đồng thời cả Backend (port 8000) và Frontend (port 5173)
```

## Backend Quick Commands (trong `backend/`)
```bash
make dev         # Chạy MinIO docker và FastAPI server
make test        # Chạy pytest
make lint        # Chạy ruff lint và format
make migrate     # Chạy alembic upgrade head
```

## Frontend Quick Commands (trong `frontend/`)
```bash
npm run dev      # Chạy Vite dev server
npm run lint     # Chạy oxlint
npm run build    # Build production bundle
```
