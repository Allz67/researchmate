# One-click launcher for ResearchMate (Backend FastAPI + Frontend Next.js)
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Write-Host "Starting ResearchMate Backend (http://127.0.0.1:8000)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\backend'; & '.\.venv\Scripts\uvicorn.exe' app.main:app --host 127.0.0.1 --port 8000"

Start-Sleep -Seconds 2
Write-Host "Starting ResearchMate Frontend (http://localhost:3000)..." -ForegroundColor Yellow
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\frontend'; npm run dev"

Write-Host "ResearchMate is launching! Open http://localhost:3000 in your browser." -ForegroundColor Green
