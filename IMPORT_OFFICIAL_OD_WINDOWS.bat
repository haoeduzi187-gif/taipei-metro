@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title METRO PULSE TAIPEI - Official OD Import

chcp 65001 >nul

echo.
echo ==================================================
echo   METRO PULSE TAIPEI - Official OD Import
echo ==================================================
echo.
echo Project folder: %CD%
echo.

set "PY_CMD="
where py >nul 2>nul
if not errorlevel 1 set "PY_CMD=py -3"
if not defined PY_CMD (
  where python >nul 2>nul
  if not errorlevel 1 set "PY_CMD=python"
)

if not defined PY_CMD (
  echo [ERROR] Python 3 was not found on this computer.
  echo Please install Python 3.10 or newer from:
  echo https://www.python.org/downloads/windows/
  echo During installation, enable "Add python.exe to PATH".
  goto fail
)

echo [1/4] Checking Python version...
%PY_CMD% --version
if errorlevel 1 goto fail

if not exist ".venv\Scripts\python.exe" (
  echo.
  echo [2/4] Creating virtual environment...
  %PY_CMD% -m venv .venv
  if errorlevel 1 goto fail
) else (
  echo.
  echo [2/4] Existing virtual environment found.
)

echo.
echo [3/4] Installing required packages...
.venv\Scripts\python.exe -m pip install --upgrade pip
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto fail

echo.
echo [4/4] Importing official Taipei Metro OD CSV files...
echo This may take a while. Keep this window open.
.venv\Scripts\python.exe scripts\import_official_od.py %*
if errorlevel 1 goto fail

echo.
echo ==================================================
echo   IMPORT FINISHED
echo   Check data\od-status.json for the import summary.
echo ==================================================
echo.
pause
exit /b 0

:fail
echo.
echo ==================================================
echo   IMPORT DID NOT FINISH
echo   Please take a screenshot of this window and send it.
echo ==================================================
echo.
pause
exit /b 1
