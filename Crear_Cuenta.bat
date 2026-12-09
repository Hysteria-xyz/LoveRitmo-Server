@echo off
setlocal
cd /d "%~dp0"
rem Crea una cuenta del servidor privado. La contrasena se pide sin mostrarla.
set /p ACCOUNT_USER=Usuario nuevo (3-16 letras, numeros o _): 
".venv\Scripts\python.exe" servidor\login\accounts.py --config server.json crear "%ACCOUNT_USER%"
pause
