@echo off
setlocal
cd /d "%~dp0"
rem Crea una cuenta del servidor privado. La contrasena se pide sin mostrarla.
set /p ACCOUNT_USER=Usuario nuevo (3-16 letras, numeros o _): 
set ACCOUNT_GENDER=chico
choice /c HM /n /m "Personaje: chico (H) o chica (M)? "
if errorlevel 2 set ACCOUNT_GENDER=chica
".venv\Scripts\python.exe" servidor\login\accounts.py --config server.json crear "%ACCOUNT_USER%" --genero %ACCOUNT_GENDER%
pause
