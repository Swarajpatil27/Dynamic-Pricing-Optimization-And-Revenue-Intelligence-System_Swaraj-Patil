# Starts PricePilot AI Backend (FastAPI :8000) and Frontend (Next.js :3000)
# Next.js proxies /api/backend/* to FastAPI so everything works on ONE URL: http://localhost:3000

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backendDir = Join-Path $root "backend"
$frontendDir = Join-Path $root "frontend"
$venvPython = Join-Path $backendDir "venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Error "Backend virtual environment not found at $venvPython"
    exit 1
}

Write-Host "Starting PricePilot AI Backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
$backend = Start-Process -FilePath $venvPython `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory $backendDir `
    -PassThru

Start-Sleep -Seconds 3

Write-Host "Starting PricePilot AI Frontend on http://localhost:3000 ..." -ForegroundColor Green
$frontend = Start-Process -FilePath "npm.cmd" `
    -ArgumentList "run", "start", "--", "-p", "3000" `
    -WorkingDirectory $frontendDir `
    -PassThru

Write-Host ""
Write-Host "PricePilot AI is running!" -ForegroundColor Yellow
Write-Host "Unified App Link : http://localhost:3000"
Write-Host "Backend API Docs : http://localhost:3000/api/backend/docs"
Write-Host "Press Ctrl+C to stop both servers."
Write-Host ""

try {
    Wait-Process -Id $backend.Id, $frontend.Id
} finally {
    Stop-Process -Id $backend.Id -ErrorAction SilentlyContinue
    Stop-Process -Id $frontend.Id -ErrorAction SilentlyContinue
}
