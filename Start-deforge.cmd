@echo off
setlocal
pushd "%~dp0" || exit /b 1
title deforge - Local workspace
if not exist "web\dist\index.html" (
    echo The web client is missing. Build it from source as described in README.md.
    goto failed
)
if not exist ".venv\Scripts\python.exe" (
    echo Creating a private Python 3.12 environment for deforge...
    py -3.12 -m venv .venv
    if errorlevel 1 goto failed
)
if exist ".venv\deforge-requirements.txt" (
    fc /b "requirements.txt" ".venv\deforge-requirements.txt" >nul 2>&1
    if not errorlevel 1 goto ready
)
echo Installing the required Python packages...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
copy /y "requirements.txt" ".venv\deforge-requirements.txt" >nul
:ready
echo Starting the local PostgreSQL service using Docker Desktop...
".venv\Scripts\python.exe" -m core.local
if errorlevel 1 goto failed
echo Starting deforge in offline mode. Keep this window private.
".venv\Scripts\python.exe" -m core
if errorlevel 1 goto failed
popd
exit /b 0
:failed
echo.
echo Check Python 3.12, Docker Desktop, and the instructions in README.md.
popd
pause
exit /b 1
