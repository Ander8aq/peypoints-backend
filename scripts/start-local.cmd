@echo off
setlocal
cd /d "%~dp0.."

set PORT=%1
if "%PORT%"=="" set PORT=8000

if not exist ".venv\Scripts\python.exe" (
    call "%~dp0setup-local.cmd"
    if errorlevel 1 exit /b 1
)

echo.
echo ==============================================================
echo   PeyPoints Backend corriendo en Localhost (Puerto %PORT%)
echo ==============================================================
echo   Consola Interactiva : http://localhost:%PORT%/dev-console
echo   Swagger UI (/docs)  : http://localhost:%PORT%/docs
echo   Healthcheck         : http://localhost:%PORT%/health
echo   WebSocket Tablero   : ws://localhost:%PORT%/ws/tablero
echo ==============================================================
echo   Presiona Ctrl + C para detener el servidor.
echo.

".venv\Scripts\python.exe" seed.py
".venv\Scripts\python.exe" -m uvicorn app.main:app --reload --host 0.0.0.0 --port %PORT%
