#!/bin/bash
# Script khởi chạy hệ thống Lost & Found trên Linux

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "========================================================"
echo "  Đang khởi động Lost & Found Object Matching System"
echo "========================================================"

# 1. Khởi động Backend FastAPI
echo -e "\n[1/2] Khởi động Backend FastAPI..."
(
    cd "$ROOT_DIR/backend" || exit 1
    source .venv/bin/activate
    export PYTHONIOENCODING=utf-8
    uvicorn app.main:app --reload --port 8000
) &
BACKEND_PID=$!

# 2. Khởi động Frontend (Vite React)
echo -e "\n[2/2] Khởi động Frontend (Vite React)..."
(
    cd "$ROOT_DIR/frontend" || exit 1
    npm run dev
) &
FRONTEND_PID=$!

echo ""
echo "========================================================"
echo "  Hệ thống đã được khởi chạy!"
echo "  - Frontend:      http://localhost:5173"
echo "  - Backend API:   http://localhost:8000"
echo "  - Swagger Docs:  http://localhost:8000/docs"
echo "  - Storage:       Supabase S3 Storage (backend/.env)"
echo "  (Nhấn Ctrl+C để dừng toàn bộ dịch vụ)"
echo "========================================================"

# Bắt tín hiệu Ctrl+C / SIGTERM để tắt cả hai tiến trình
cleanup() {
    echo -e "\nĐang dừng Backend và Frontend..."
    kill "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null
    wait "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null
    echo "Đã dừng toàn bộ dịch vụ."
    exit 0
}
trap cleanup SIGINT SIGTERM

wait
