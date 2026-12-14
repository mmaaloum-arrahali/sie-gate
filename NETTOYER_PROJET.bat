@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"
echo Nettoyage des anciens artefacts de recette et sauvegardes deja compressees.
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0outils\NETTOYER_PROJET.ps1"
set "RESULT=%ERRORLEVEL%"
echo.
pause
exit /b %RESULT%
