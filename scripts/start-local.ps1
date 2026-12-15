param(
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "No se encontro .venv para Windows. Ejecutando setup-local.ps1..." -ForegroundColor Yellow
    & (Join-Path $PSScriptRoot "setup-local.ps1")
}

Write-Host ""
Write-Host "==============================================================" -ForegroundColor Cyan
Write-Host "  PeyPoints Backend corriendo en Localhost (Puerto $Port)" -ForegroundColor Cyan
Write-Host "==============================================================" -ForegroundColor Cyan
Write-Host "  Consola Interactiva : http://localhost:$Port/dev-console" -ForegroundColor Green
Write-Host "  Swagger UI (/docs)  : http://localhost:$Port/docs" -ForegroundColor Green
Write-Host "  Healthcheck         : http://localhost:$Port/health" -ForegroundColor Green
Write-Host "  WebSocket Tablero   : ws://localhost:$Port/ws/tablero" -ForegroundColor Green
Write-Host "==============================================================" -ForegroundColor Cyan
Write-Host "  Presiona Ctrl + C para detener el servidor." -ForegroundColor DarkGray
Write-Host ""

& $VenvPython seed.py
& $VenvPython -m uvicorn app.main:app --reload --host 0.0.0.0 --port $Port
