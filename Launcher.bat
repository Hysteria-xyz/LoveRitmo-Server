@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv
    if errorlevel 1 goto missing
)
".venv\Scripts\python.exe" -c "import pefile, frida, tkinter" >nul 2>nul
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto failed
)
set "PATH=%CD%\.venv\Scripts;%PATH%"
".venv\Scripts\python.exe" cliente\first_run.py
if errorlevel 1 goto failed
exit /b 0
:missing
echo Instala Python 3.11 o superior para Windows con el lanzador py y Tkinter.
pause
exit /b 1
:failed
echo La operacion no termino. Revisa el mensaje anterior y evidence\setup-error.log.
pause
exit /b 1
