@echo off
setlocal
cd /d "%~dp0.."
if not exist "data\security" mkdir "data\security"
echo Ce poste utilisera un code Manager/Admin. Minimum 8 caracteres.
set /p "NEWPIN=Choisir le code : "
if "%NEWPIN%"=="" exit /b 1
powershell -NoProfile -Command "if ('%NEWPIN%'.Length -lt 8) {exit 1}"
if errorlevel 1 (
 echo Code trop court.
 pause
 exit /b 1
)
<nul set /p "=%NEWPIN%" >"data\security\manager_pin.txt"
echo Code enregistre pour ce poste. Ne partagez pas ce fichier.
pause
