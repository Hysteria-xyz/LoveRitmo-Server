@echo off
setlocal
cd /d "%~dp0"
if exist "..\.venv\Scripts\pythonw.exe" (
    start "" "..\.venv\Scripts\pythonw.exe" "%~dp0music_porter.py"
    exit /b 0
)
if exist "..\.venv\Scripts\python.exe" (
    "..\.venv\Scripts\python.exe" "%~dp0music_porter.py"
    if errorlevel 1 pause
    exit /b %errorlevel%
)
py -3 "%~dp0music_porter.py"
if errorlevel 1 pause
exit /b %errorlevel%
