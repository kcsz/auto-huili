@echo off
setlocal

cd /d "%~dp0"
title Auto Huili Launcher

set "HOST=127.0.0.1"
set "PORT=5004"
set "ADMIN_URL=http://%HOST%:%PORT%/admin"

if exist ".conda\python.exe" (
  set "PYTHON_EXE=.conda\python.exe"
) else (
  set "PYTHON_EXE=python"
)

echo [INFO] Workspace: %CD%
echo [INFO] Admin URL: %ADMIN_URL%
echo [INFO] Running preflight and frontend build...
%PYTHON_EXE% launcher.py --build-frontend
if errorlevel 1 (
  echo [ERROR] Launcher preflight failed.
  pause
  exit /b 1
)

echo [INFO] Starting admin server window...
start "Auto Huili Server" cmd /k "cd /d %CD% && set HOST=%HOST% && set PORT=%PORT% && %PYTHON_EXE% run_admin_server.py"

echo [INFO] Starting task worker window...
start "Auto Huili Worker" cmd /k "cd /d %CD% && %PYTHON_EXE% run_task_worker.py"

echo [INFO] Opening admin page...
start "" "%ADMIN_URL%"

echo [INFO] Launcher completed.
echo [INFO] Server window keeps the backend alive.
echo [INFO] Worker window consumes queued tasks from the admin center.
pause
