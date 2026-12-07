#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "=========================================="
echo " [1/2] Đang kiểm tra Backend (FastAPI)..."
echo "=========================================="
cd "$ROOT_DIR/backend"

if [ -x ".venv/bin/ruff" ] && [ -x ".venv/bin/pytest" ]; then
    RUFF_BIN=".venv/bin/ruff"
    PYTEST_BIN=".venv/bin/pytest"
elif [ -x ".venv/Scripts/ruff.exe" ] && [ -x ".venv/Scripts/pytest.exe" ]; then
    RUFF_BIN=".venv/Scripts/ruff.exe"
    PYTEST_BIN=".venv/Scripts/pytest.exe"
else
    echo "✗ Chưa tìm thấy .venv (ruff/pytest) trong backend! Chạy 'uv sync' trước." >&2
    exit 1
fi

"$RUFF_BIN" check app/ tests/
"$RUFF_BIN" format --check app/
echo "✓ Backend Lint & Format Check: PASS"
"$PYTEST_BIN" tests/ -m "not integration"
echo "✓ Backend Tests: PASS"

echo ""
echo "=========================================="
echo " [2/2] Đang kiểm tra Frontend (React)..."
echo "=========================================="
cd "$ROOT_DIR/frontend"

if [ ! -d "node_modules" ]; then
    echo "✗ Chưa cài node_modules trong frontend! Chạy 'npm install' trước." >&2
    exit 1
fi

npm run lint
echo "✓ Frontend Lint: PASS"
npm run build
echo "✓ Frontend Build: PASS"

echo ""
echo "🎉 TẤT CẢ CÁC CỔNG KIỂM ĐỊNH ĐÃ PASS! SẴN SÀNG COMMIT/SHIP."
