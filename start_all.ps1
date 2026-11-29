# Script khoi chay he thong Lost & Found tren Windows PowerShell
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "  Dang khoi dong Lost & Found Object Matching System" -ForegroundColor Green
Write-Host "========================================================" -ForegroundColor Cyan

# 1. Khoi dong Backend trong cua so moi
Write-Host "`n[1/2] Mo tien trinh Backend FastAPI..." -ForegroundColor Yellow
$backendCmd = "`$env:PYTHONIOENCODING='utf-8'; cd '$PSScriptRoot\backend'; .\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $backendCmd

# 2. Khoi dong Frontend trong cua so moi
Write-Host "`n[2/2] Mo tien trinh Frontend React..." -ForegroundColor Yellow
$frontendCmd = "cd '$PSScriptRoot\frontend'; npm run dev"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $frontendCmd

Write-Host "`n========================================================" -ForegroundColor Cyan
Write-Host "  He thong dang chay tai cac dia chi:" -ForegroundColor Green
Write-Host "  - Frontend:      http://localhost:5173" -ForegroundColor White
Write-Host "  - Backend API:   http://localhost:8000" -ForegroundColor White
Write-Host "  - API Swagger:   http://localhost:8000/docs" -ForegroundColor White
Write-Host "  - Storage:       Supabase S3 Storage (cau hinh trong backend/.env)" -ForegroundColor White
Write-Host "========================================================`n" -ForegroundColor Cyan
