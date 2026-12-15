# Start the web app locally:  .\run.ps1
# Creates the virtual environment on first run (everything stays inside this folder).
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$env:UV_CACHE_DIR = Join-Path $PSScriptRoot ".uv-cache"

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "First run: creating .venv and installing packages..." -ForegroundColor Cyan
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        uv venv --python 3.13 .venv
        uv pip install --python .venv\Scripts\python.exe -r requirements-dev.txt
    } else {
        py -3.13 -m venv .venv
        .venv\Scripts\python.exe -m pip install -r requirements-dev.txt
    }
}

$port = 8000
Write-Host "Starting on http://127.0.0.1:$port  (press Ctrl+C to stop)" -ForegroundColor Green
Start-Process "http://127.0.0.1:$port"
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port $port
