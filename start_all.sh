#!/usr/bin/env bash
# Script khởi chạy hệ thống Lost & Found trên Linux / macOS
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PIDS=()

echo "========================================================"
echo "  Đang khởi động Lost & Found Object Matching System"
echo "========================================================"

# 1. Khởi động Backend FastAPI
echo -e "\n[1/3] Khởi động Backend FastAPI..."
(
    cd "$ROOT_DIR/backend"
    # shellcheck disable=SC1091
    source .venv/bin/activate
    export PYTHONIOENCODING=utf-8
    exec uvicorn app.main:app --reload --port 8000
) &
PIDS+=($!)

# 2. Khởi động AI Pipeline RQ Worker
echo -e "\n[2/3] Khởi động AI Pipeline Worker (RQ)..."
(
    cd "$ROOT_DIR/backend"
    # shellcheck disable=SC1091
    source .venv/bin/activate
    export PYTHONIOENCODING=utf-8
    exec python -m app.infrastructure.queue.worker
) &
PIDS+=($!)

# 3. Khởi động Frontend (Vite React)
echo -e "\n[3/3] Khởi động Frontend (Vite React)..."
(
    cd "$ROOT_DIR/frontend"
    exec npm run dev
) &
PIDS+=($!)

echo ""
echo "========================================================"
echo "  Hệ thống đã được khởi chạy!"
echo "  - Frontend:      http://localhost:5173"
echo "  - Backend API:   http://localhost:8000"
echo "  - Swagger Docs:  http://localhost:8000/docs"
echo "  - AI Worker:     Redis RQ (app.infrastructure.queue.worker)"
echo "  - Storage:       Supabase S3 Storage (backend/.env)"
echo "  (Nhấn Ctrl+C để dừng toàn bộ dịch vụ)"
echo "========================================================"

# Bắt tín hiệu Ctrl+C / SIGTERM để tắt sạch toàn bộ tiến trình con
cleanup() {
    echo -e "\nĐang dừng Backend, AI Worker và Frontend..."
    for pid in "${PIDS[@]}"; do
        pkill -P "$pid" 2>/dev/null || true
        kill "$pid" 2>/dev/null || true
    done
    wait "${PIDS[@]}" 2>/dev/null || true
    echo "Đã dừng toàn bộ dịch vụ."
    exit 0
}
trap cleanup SIGINT SIGTERM

wait
