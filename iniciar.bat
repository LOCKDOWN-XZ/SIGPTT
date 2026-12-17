@echo off
setlocal EnableExtensions
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo No existe el entorno virtual. Ejecuta setup.bat primero.
    pause
    exit /b 1
)
if not exist ".env" (
    echo No existe .env. Ejecuta setup.bat para crear la configuracion local.
    pause
    exit /b 1
)

set "VENV_PY=%CD%\.venv\Scripts\python.exe"
echo Comprobando la base de datos y sus tablas...
"%VENV_PY%" -m flask --app app:create_app init-db
if errorlevel 1 (
    echo SIGPTT no pudo preparar la base. Revisa DATABASE_URL en .env.
    pause
    exit /b 1
)
"%VENV_PY%" -m flask --app app:create_app check-db
if errorlevel 1 (
    echo SIGPTT no pudo conectarse a la base. Revisa DATABASE_URL en .env.
    pause
    exit /b 1
)

echo.
echo Abriendo http://127.0.0.1:5001
echo Presiona Ctrl+C en esta ventana para detener el servidor.
"%VENV_PY%" run.py
if errorlevel 1 (
    echo.
    echo El servidor se detuvo con un error. Revisa la configuracion y el puerto en .env.
    pause
    exit /b 1
)
