@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0.."
title IPBox Case Intelligence - Tests du front
set "PYEXE="
if exist "%CD%\runtime\python\python.exe" set "PYEXE=%CD%\runtime\python\python.exe"
if not defined PYEXE for /f "delims=" %%P in ('where python.exe 2^>nul') do if not defined PYEXE set "PYEXE=%%P"
echo ======================================================================
echo   TESTS DU FRONT DE BOUT EN BOUT (bac a sable : vos donnees ne sont pas modifiees)
echo   Necessite (une seule fois) : pip install playwright  puis  python -m playwright install chromium
echo   Si le navigateur manque, le script propose de l'installer lui-meme.
echo   Options utiles : --skip pannes_api (plus rapide)   --only accessibilite
echo ======================================================================
if defined PYEXE (
  "%PYEXE%" outils\front_e2e.py %*
) else (
  py -3 outils\front_e2e.py %*
)
echo.
pause
