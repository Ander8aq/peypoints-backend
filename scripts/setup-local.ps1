$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "=== PeyPoints Backend :: Configuracion Local (Windows) ===" -ForegroundColor Cyan

$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    if (Test-Path ".venv") {
        Write-Host "Eliminando .venv incompatible de otro sistema operativo..." -ForegroundColor Yellow
        Remove-Item -Recurse -Force ".venv"
    }
    Write-Host "Creando entorno virtual .venv..." -ForegroundColor Cyan
    python -m venv .venv
}

Write-Host "Instalando dependencias fijadas..." -ForegroundColor Cyan
& $VenvPython -m pip install -r requirements-dev.txt

Write-Host "Asegurando SQLAlchemy puro Python compatible con Control Inteligente de Aplicaciones de Windows..." -ForegroundColor Cyan
$env:DISABLE_SQLALCHEMY_CEXT = "1"
& $VenvPython -m pip install --force-reinstall --no-deps --no-binary sqlalchemy SQLAlchemy==2.1.10
Remove-Item Env:\DISABLE_SQLALCHEMY_CEXT -ErrorAction SilentlyContinue

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Archivo .env creado desde .env.example." -ForegroundColor Green
} else {
    Write-Host "Archivo .env existente detectado (conservado sin cambios)." -ForegroundColor Green
}

Write-Host "Ejecutando script semilla idempotente (seed.py)..." -ForegroundColor Cyan
& $VenvPython seed.py

Write-Host "Ejecutando suite de pruebas (pytest)..." -ForegroundColor Cyan
& $VenvPython -m pytest -v

Write-Host ""
Write-Host "Entorno local listo. Inicia el servidor con: .\scripts\start-local.ps1" -ForegroundColor Green
