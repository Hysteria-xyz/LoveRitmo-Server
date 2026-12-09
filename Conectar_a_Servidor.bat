@echo off
setlocal
cd /d "%~dp0"
rem Conecta tu copia del juego a un servidor privado. Necesita la preparacion inicial (Launcher.bat).
if not exist ".venv\Scripts\python.exe" (
    echo Primero abre Launcher.bat una vez para preparar el laboratorio.
    pause
    exit /b 1
)
set "PATH=%CD%\.venv\Scripts;%PATH%"
".venv\Scripts\python.exe" cliente\first_run.py --prepare-only
if errorlevel 1 goto failed
set /p SERVER_IP=IP del servidor (por ejemplo 203.0.113.7):
set /p SERVER_USER=Tu usuario:
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0cliente\start_remote.ps1" -ServerIp "%SERVER_IP%" -Username "%SERVER_USER%"
if errorlevel 1 goto failed
exit /b 0
:failed
echo No se pudo conectar. Revisa el mensaje anterior.
pause
exit /b 1
