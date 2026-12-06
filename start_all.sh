#!/bin/bash
# Script khởi chạy hệ thống Lost & Found trên Linux/macOS

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "========================================================"
echo "  Đang khởi động Lost & Found Object Matching System"
echo "========================================================"

# 1. Khởi động Backend FastAPI
echo -e "\n[1/3] Khởi động Backend FastAPI..."
(
    cd "$ROOT_DIR/backend" || exit 1
    # shellcheck disable=SC1091
    source .venv/bin/activate
    export PYTHONIOENCODING=utf-8
    exec uvicorn app.main:app --reload --port 8000
) &
BACKEND_PID=$!

# 2. Khởi động RQ AI Pipeline Worker
echo -e "\n[2/3] Khởi động RQ AI Pipeline Worker..."
(
    cd "$ROOT_DIR/backend" || exit 1
    # shellcheck disable=SC1091
    source .venv/bin/activate
    export PYTHONIOENCODING=utf-8
    exec python -m app.infrastructure.queue.worker
) &
WORKER_PID=$!

# 3. Khởi động Frontend (Vite React)
echo -e "\n[3/3] Khởi động Frontend (Vite React)..."
(
    cd "$ROOT_DIR/frontend" || exit 1
    exec npm run dev
) &
FRONTEND_PID=$!

echo ""
echo "========================================================"
echo "  Hệ thống đã được khởi chạy!"
echo "  - Frontend:      http://localhost:5173"
echo "  - Backend API:   http://localhost:8000"
echo "  - Swagger Docs:  http://localhost:8000/docs"
echo "  - RQ Worker:     AI Pipeline Queue (Redis)"
echo "  - Storage:       Supabase S3 Storage (backend/.env)"
echo "  (Nhấn Ctrl+C để dừng toàn bộ dịch vụ)"
echo "========================================================"

# Bắt tín hiệu Ctrl+C / SIGTERM để tắt toàn bộ tiến trình con
cleanup() {
    echo -e "\nĐang dừng Backend, RQ Worker và Frontend..."
    for pid in "$BACKEND_PID" "$WORKER_PID" "$FRONTEND_PID"; do
        if [ -n "$pid" ]; then
            pkill -P "$pid" 2>/dev/null || true
            kill "$pid" 2>/dev/null || true
        fi
    done
    wait "$BACKEND_PID" "$WORKER_PID" "$FRONTEND_PID" 2>/dev/null || true
    echo "Đã dừng toàn bộ dịch vụ."
    exit 0
}
trap cleanup SIGINT SIGTERM

wait
