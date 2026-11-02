@echo off
chcp 65001 >nul
echo ========================================================
echo   Dang khoi dong Lost ^& Found Object Matching System
echo ========================================================

echo [1/3] Khoi dong MinIO Object Storage (Docker)...
docker compose -f backend\docker-compose.yml up -d minio
if %ERRORLEVEL% NEQ 0 (
    echo [CANH BAO] Khong the khoi dong Docker container MinIO. Hay dam bao Docker Desktop dang chay!
)

echo [2/3] Khoi dong Backend FastAPI...
start "Lost and Found Backend (FastAPI)" cmd /k "chcp 65001 >nul & set PYTHONIOENCODING=utf-8 & cd backend & .venv\Scripts\uvicorn.exe app.main:app --reload --port 8000"

echo [3/3] Khoi dong Frontend (Vite React)...
start "Lost and Found Frontend (Vite)" cmd /k "cd frontend & npm run dev"

echo.
echo ========================================================
echo   He thong da duoc khoi chay!
echo   - Frontend:      http://localhost:5173
echo   - Backend API:   http://localhost:8000
echo   - Swagger Docs:  http://localhost:8000/docs
echo   - MinIO Console: http://localhost:9001 (minioadmin / minioadmin)
echo ========================================================
pause
