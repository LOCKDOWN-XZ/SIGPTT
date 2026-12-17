@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ============================================================
echo SIGPTT - Preparacion local para Windows
echo ============================================================

set "PYTHON_LAUNCHER="
py -3 --version >nul 2>&1
if not errorlevel 1 set "PYTHON_LAUNCHER=py -3"
if not defined PYTHON_LAUNCHER (
    python --version >nul 2>&1
    if not errorlevel 1 set "PYTHON_LAUNCHER=python"
)
if not defined PYTHON_LAUNCHER (
    echo ERROR: No se encontro Python. Instala Python 3.10 o posterior
    echo desde python.org y marca "Add Python to PATH".
    pause
    exit /b 1
)

%PYTHON_LAUNCHER% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 (
    python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if errorlevel 1 (
        echo ERROR: SIGPTT requiere Python 3.10 o posterior.
        %PYTHON_LAUNCHER% --version
        pause
        exit /b 1
    )
    set "PYTHON_LAUNCHER=python"
)

if not exist ".venv\Scripts\python.exe" (
    echo Creando entorno virtual...
    %PYTHON_LAUNCHER% -m venv .venv
    if errorlevel 1 goto :error
)

set "VENV_PY=%CD%\.venv\Scripts\python.exe"
"%VENV_PY%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 (
    echo ERROR: El entorno .venv existente no usa Python 3.10 o posterior.
    echo Elimina manualmente solo .venv para recrear el entorno.
    pause
    exit /b 1
)

if not exist ".env" (
    copy ".env.example" ".env" >nul
    if errorlevel 1 goto :error
    echo Se creo .env con SQLite local. El archivo se conserva en futuras ejecuciones.
)

echo Instalando dependencias de la aplicacion...
"%VENV_PY%" -m pip install --upgrade pip
if errorlevel 1 goto :error
"%VENV_PY%" -m pip install -r requirements.txt
if errorlevel 1 goto :error

echo Inicializando tablas sin borrar informacion existente...
"%VENV_PY%" -m flask --app app:create_app init-db
if errorlevel 1 goto :error

echo Cargando datos ficticios solo si la base esta vacia y APP_ENV no es produccion...
"%VENV_PY%" database\seed.py
if errorlevel 1 goto :error

echo.
echo Instalacion lista. Ejecuta iniciar.bat para abrir SIGPTT.
echo Direccion local: http://127.0.0.1:5001
pause
exit /b 0

:error
echo.
echo ERROR: La preparacion no termino. Revisa el mensaje anterior.
echo Comprueba conexion a Internet durante la instalacion de paquetes,
echo permisos de escritura en esta carpeta y la configuracion de .env.
pause
exit /b 1
