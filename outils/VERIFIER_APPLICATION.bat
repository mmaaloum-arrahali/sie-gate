@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0.."
title IPBox Case Intelligence - Verification
echo ======================================================================
echo   VERIFICATION DE L'APPLICATION
echo ======================================================================
echo   Donnees, regles metier, parcours, payloads reels, couverture des exercices et ecrans.
echo.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0launcher.ps1" -Mode Verify
set "RESULT=%ERRORLEVEL%"
echo.
pause
exit /b %RESULT%
