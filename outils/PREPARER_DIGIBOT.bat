@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0.."
echo Preparation du navigateur DigiBot pilote par IPBox.
echo Aucun mot de passe ne sera demande dans IPBox.
set "PYEXE="
for /f "delims=" %%P in ('where python.exe 2^>nul') do if not defined PYEXE set "PYEXE=%%P"
if not defined PYEXE (
  echo Python avec pip est necessaire pour cette option. Installez Python 3.10 ou plus.
  pause
  exit /b 1
)
"%PYEXE%" -c "import playwright.sync_api" >nul 2>&1
if not errorlevel 1 goto :ready
echo Installation facultative de Playwright pour controler Microsoft Edge...
"%PYEXE%" -m pip install --user playwright
if errorlevel 1 (
 echo Impossible d'installer Playwright. Verifiez l'acces aux paquets Python.
 pause
 exit /b 1
)
:ready
echo Pret. Microsoft Edge doit etre installe sur Windows.
echo Connectez-vous via la fenetre Edge de DigiBot et revenez dans IPBox.
pause
