@echo off
setlocal
cd /d "%~dp0.."

echo === PeyPoints Backend :: Configuracion Local (Windows) ===

if not exist ".venv\Scripts\python.exe" (
    if exist ".venv" (
        echo Eliminando .venv incompatible...
        rmdir /s /q ".venv"
    )
    echo Creando entorno virtual .venv...
    python -m venv .venv
    if errorlevel 1 exit /b 1
)

echo Instalando dependencias fijadas...
".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt
if errorlevel 1 exit /b 1

echo Asegurando SQLAlchemy puro Python compatible con Windows...
set DISABLE_SQLALCHEMY_CEXT=1
".venv\Scripts\python.exe" -m pip install --force-reinstall --no-deps --no-binary sqlalchemy SQLAlchemy==2.1.10
set DISABLE_SQLALCHEMY_CEXT=
if errorlevel 1 exit /b 1

if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo Archivo .env creado desde .env.example.
) else (
    echo Archivo .env existente conservado sin cambios.
)

echo Ejecutando script semilla idempotente (seed.py)...
".venv\Scripts\python.exe" seed.py
if errorlevel 1 exit /b 1

echo Ejecutando suite de pruebas (pytest)...
".venv\Scripts\python.exe" -m pytest -v
if errorlevel 1 exit /b 1

echo.
echo Entorno listo. Inicia el servidor con: scripts\start-local.cmd
