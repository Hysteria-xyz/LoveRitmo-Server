@echo off
setlocal
cd /d "%~dp0"
rem Inicia el login server y el game server segun server.json.
if not exist ".venv\Scripts\python.exe" (
    echo Primero abre Launcher.bat una vez para preparar el laboratorio.
    pause
    exit /b 1
)
if not exist "server.json" (
    copy /-y server.example.json server.json >nul
    echo Se creo server.json. Editalo: pon tu IP publica en public_address y vuelve a abrir este archivo.
    notepad server.json
    exit /b 0
)
set "PATH=%CD%\.venv\Scripts;%PATH%"
".venv\Scripts\python.exe" cliente\first_run.py --prepare-only
if errorlevel 1 goto failed
if not exist evidence mkdir evidence
echo Servidor privado en marcha. Cierra esta ventana o pulsa Ctrl+C para detenerlo.
".venv\Scripts\python.exe" servidor\main.py --config server.json --log evidence\server-public.ndjson
if errorlevel 1 goto failed
exit /b 0
:failed
echo El servidor se detuvo con un error. Revisa el mensaje anterior.
pause
exit /b 1
