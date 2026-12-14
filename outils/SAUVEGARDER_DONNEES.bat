@echo off
setlocal EnableExtensions
cd /d "%~dp0.."
chcp 65001 >nul
if not exist "data\backups" mkdir "data\backups"
for /f %%S in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "STAMP=%%S"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$items=@(); if(Test-Path 'data\ipbox.db'){$items+='data\ipbox.db'}; if(Test-Path 'data\documents'){$items+='data\documents'}; if(Test-Path 'data\sources'){$items+='data\sources'}; if($items.Count -eq 0){exit 3}; Compress-Archive -Force -Path $items -DestinationPath ('data\backups\ipbox_backup_%STAMP%.zip')"
if errorlevel 1 (
  echo [ERREUR] Echec de la sauvegarde.
  pause
  exit /b 1
)
echo Sauvegarde creee : data\backups\ipbox_backup_%STAMP%.zip
pause
