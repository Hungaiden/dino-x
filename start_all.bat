@echo off
chcp 65001 >nul
echo ========================================================
echo   Dang khoi dong Lost ^& Found Object Matching System
echo ========================================================

echo [1/3] Khoi dong Backend FastAPI...
start "Lost and Found Backend (FastAPI)" cmd /k "chcp 65001 >nul & set PYTHONIOENCODING=utf-8 & cd /d "%~dp0backend" & .venv\Scripts\uvicorn.exe app.main:app --reload --port 8000"

echo [2/3] Khoi dong AI Pipeline Worker (RQ)...
start "Lost and Found AI Worker (RQ)" cmd /k "chcp 65001 >nul & set PYTHONIOENCODING=utf-8 & cd /d "%~dp0backend" & .venv\Scripts\python.exe -m app.infrastructure.queue.worker"

echo [3/3] Khoi dong Frontend (Vite React)...
start "Lost and Found Frontend (Vite)" cmd /k "cd /d "%~dp0frontend" & npm run dev"

echo.
echo ========================================================
echo   He thong da duoc khoi chay!
echo   - Frontend:      http://localhost:5173
echo   - Backend API:   http://localhost:8000
echo   - Swagger Docs:  http://localhost:8000/docs
echo   - AI Worker:     Redis RQ (app.infrastructure.queue.worker)
echo   - Storage:       Supabase S3 Storage (backend/.env)
echo ========================================================
pause
