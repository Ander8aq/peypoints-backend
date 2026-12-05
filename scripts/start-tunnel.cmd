@echo off
setlocal

set PORT=%1
if "%PORT%"=="" set PORT=8000

where cloudflared >nul 2>nul
if errorlevel 1 (
    echo No se encontro 'cloudflared' instalado en este equipo.
    echo Instalalo ejecutando en tu terminal:
    echo   winget install --id Cloudflare.cloudflared -e
    exit /b 1
)

echo.
echo === Iniciando Tunel HTTPS hacia http://localhost:%PORT% ===
echo 1. Asegurate de tener corriendo scripts\start-local.cmd en otra ventana.
echo 2. Copia la URL https://xxxx.trycloudflare.com que aparecera abajo:
echo    - Webhook Pey : https://xxxx.trycloudflare.com/webhooks/pey
echo    - API Frontend: https://xxxx.trycloudflare.com
echo    - WS Tablero  : wss://xxxx.trycloudflare.com/ws/tablero
echo.

cloudflared tunnel --url http://localhost:%PORT%
