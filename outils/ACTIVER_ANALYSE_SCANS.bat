@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0.." || exit /b 1
title IPBox Case Intelligence - Activation OCR V7.2

set "PYEXE="
set "USEPYLAUNCHER="
if exist "%CD%\runtime\python\python.exe" set "PYEXE=%CD%\runtime\python\python.exe"
if not defined PYEXE for /f "delims=" %%P in ('where python.exe 2^>nul') do if not defined PYEXE set "PYEXE=%%P"
if not defined PYEXE (
  py -3 -c "import sys; assert sys.version_info >= (3,10)" >nul 2>&1 && set "USEPYLAUNCHER=1"
)

if not defined PYEXE if not defined USEPYLAUNCHER goto :nopython

echo ================================================================
echo   IPBox Case Intelligence - OCR LOCAL V7.2
echo ================================================================
echo Cette activation installe/verifie 2 moteurs complementaires :
echo   - Tesseract 5 : moteur prioritaire pour les courriers fiscaux FR
echo   - RapidOCR 3 + ONNX Runtime : moteur local complementaire/fallback
echo.
echo Le test final effectue une VRAIE reconnaissance OCR.
echo.

call :pipcmd --version >nul 2>&1
if errorlevel 1 (
  echo [1/4] Activation de pip...
  if defined USEPYLAUNCHER (py -3 -m ensurepip --upgrade) else ("%PYEXE%" -m ensurepip --upgrade)
)

echo [1/4] Test de l'environnement OCR deja present...
if defined USEPYLAUNCHER (py -3 main.py --ocr-check >nul 2>&1) else ("%PYEXE%" main.py --ocr-check >nul 2>&1)
if not errorlevel 1 (
  echo OCR deja operationnel. Aucune installation Python n'est necessaire.
  goto :final_test
)

echo Installation des dependances manquantes, sans mise a niveau forcee...
if defined USEPYLAUNCHER (
  py -3 -m pip install --disable-pip-version-check PyMuPDF Pillow pytesseract rapidocr onnxruntime
) else (
  "%PYEXE%" -m pip install --disable-pip-version-check PyMuPDF Pillow pytesseract rapidocr onnxruntime
)
if errorlevel 1 (
  echo.
  echo [ATTENTION] Installation Python incomplete. Le diagnostic final dira quel moteur manque.
  echo.
)

echo [2/4] Recherche de Tesseract 5...
set "TESSFOUND="
where tesseract.exe >nul 2>&1 && set "TESSFOUND=1"
if exist "%ProgramFiles%\Tesseract-OCR\tesseract.exe" set "TESSFOUND=1"
if exist "%ProgramFiles(x86)%\Tesseract-OCR\tesseract.exe" set "TESSFOUND=1"
if exist "%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe" set "TESSFOUND=1"

if defined TESSFOUND goto :after_tess

echo Tesseract n'est pas encore detecte.
where winget.exe >nul 2>&1
if errorlevel 1 goto :manual_tess

echo Installation de Tesseract via Windows Package Manager...
winget install -e --id UB-Mannheim.TesseractOCR --accept-source-agreements --accept-package-agreements
if errorlevel 1 goto :manual_tess

goto :after_tess

:manual_tess
echo.
echo [INFO] Installation automatique de Tesseract impossible sur ce poste.
echo RapidOCR peut quand meme assurer l'OCR local.
echo Pour Tesseract, utilise l'installateur Windows UB Mannheim recommande par la documentation Tesseract.
echo Puis relance ce fichier. Le moteur detecte aussi C:\Program Files\Tesseract-OCR\tesseract.exe

echo.

:after_tess
:final_test
echo [3/4] Test reel des moteurs OCR...
if defined USEPYLAUNCHER (
  py -3 main.py --ocr-check
) else (
  "%PYEXE%" main.py --ocr-check
)
set "OCRRC=%ERRORLEVEL%"

echo.
if "%OCRRC%"=="0" (
  echo ================================================================
  echo   OCR OPERATIONNEL - reconnaissance sur image validee
  echo ================================================================
  echo Tu peux maintenant relancer LANCER_IPBOX.bat.
  echo Les scans seront analyses en arriere-plan, page par page.
  echo.
  pause
  exit /b 0
)

echo ================================================================
echo   OCR NON VALIDE
 echo ================================================================
echo Le diagnostic ci-dessus indique exactement quel moteur manque ou echoue.
echo Relance ce fichier apres correction.
echo.
pause
exit /b %OCRRC%

:pipcmd
if defined USEPYLAUNCHER (
  py -3 -m pip %*
) else (
  "%PYEXE%" -m pip %*
)
exit /b %ERRORLEVEL%

:nopython
echo [ERREUR] Python 3.10+ non detecte. Lance d'abord LANCER_IPBOX.bat.
pause
exit /b 1
