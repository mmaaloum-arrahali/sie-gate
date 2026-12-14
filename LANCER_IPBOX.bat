@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"
title IP Boussole
echo ======================================================================
echo   IP Boussole
echo ======================================================================
echo   Verification rapide puis ouverture de l'espace consultant.
echo.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0outils\launcher.ps1" -Mode Launch
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" (
  echo.
  echo [ERREUR] Demarrage interrompu. Consultez le detail et le journal ci-dessus.
  echo Verification complete : outils\VERIFIER_APPLICATION.bat
  pause
)
exit /b %RESULT%
