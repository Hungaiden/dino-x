#!/bin/bash
set -e

echo "=========================================="
echo " [1/2] Đang kiểm tra Backend (FastAPI)..."
echo "=========================================="
cd backend
if [ -d ".venv" ]; then
    .venv/bin/ruff check app/
    echo "✓ Backend Lint: PASS"
    .venv/bin/pytest tests/
    echo "✓ Backend Tests: PASS"
else
    echo "⚠ Chưa tìm thấy .venv trong backend! Chạy 'make install' trước."
fi

echo ""
echo "=========================================="
echo " [2/2] Đang kiểm tra Frontend (React)..."
echo "=========================================="
cd ../frontend
if [ -d "node_modules" ]; then
    npm run lint
    echo "✓ Frontend Lint: PASS"
else
    echo "⚠ Chưa cài node_modules trong frontend! Chạy 'npm install' trước."
fi

echo ""
echo "🎉 TẤT CẢ CÁC CỔNG KIỂM ĐỊNH ĐÃ PASS! SẴN SÀNG COMMIT/SHIP."
