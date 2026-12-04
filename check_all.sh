#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "=========================================="
echo " [1/2] Đang kiểm tra Backend (FastAPI)..."
echo "=========================================="
cd "$ROOT_DIR/backend"

if [ -x ".venv/bin/ruff" ]; then
    VENV_BIN=".venv/bin"
elif [ -x ".venv/Scripts/ruff.exe" ]; then
    VENV_BIN=".venv/Scripts"
else
    echo "✗ Không tìm thấy .venv hợp lệ trong backend/. Hãy chạy 'uv sync' trước."
    exit 1
fi

"$VENV_BIN/ruff" check app/ tests/ ocr_service/ gdino_service/
echo "✓ Backend Lint: PASS"
"$VENV_BIN/pytest" -q tests/
echo "✓ Backend Tests: PASS"

echo ""
echo "=========================================="
echo " [2/2] Đang kiểm tra Frontend (React)..."
echo "=========================================="
cd "$ROOT_DIR/frontend"

if [ ! -d "node_modules" ]; then
    echo "✗ Chưa cài node_modules trong frontend/. Hãy chạy 'npm install' trước."
    exit 1
fi

npm run lint
echo "✓ Frontend Lint: PASS"
npm run build
echo "✓ Frontend Build: PASS"

echo ""
echo "🎉 TẤT CẢ CÁC CỔNG KIỂM ĐỊNH ĐÃ PASS! SẴN SÀNG COMMIT/SHIP."
