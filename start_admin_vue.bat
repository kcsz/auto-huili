@echo off
setlocal

cd /d "%~dp0"
title Auto Huili Admin UI

set "HOST=127.0.0.1"
set "PORT=5004"
set "ADMIN_URL=http://%HOST%:%PORT%/admin"

if exist ".conda\python.exe" (
  set "PYTHON_EXE=.conda\python.exe"
) else (
  set "PYTHON_EXE=python"
)

echo [INFO] Working directory: %CD%
echo [INFO] Admin URL: %ADMIN_URL%

if not exist "frontend\node_modules" (
  echo [INFO] Installing frontend dependencies...
  pushd frontend
  call npm.cmd install
  if errorlevel 1 (
    echo [ERROR] Frontend dependency installation failed.
    popd
    pause
    exit /b 1
  )
  popd
)

if not exist "frontend\dist\index.html" (
  echo [INFO] Building Vue admin frontend...
  pushd frontend
  call npm.cmd run build
  if errorlevel 1 (
    echo [ERROR] Frontend build failed.
    popd
    pause
    exit /b 1
  )
  popd
)

echo [INFO] Starting admin server on port %PORT%...
start "" "%ADMIN_URL%"
echo [INFO] Browser opening: %ADMIN_URL%
echo [INFO] Keep this window open while using the admin UI.
set "HOST=%HOST%"
set "PORT=%PORT%"
%PYTHON_EXE% run_admin_server.py
