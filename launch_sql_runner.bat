@echo off
title AuditRail - SQL Query Runner (Testing App)
color 0f

echo ===============================================================================
echo                   SQL Query Runner (Testing Application)
echo ===============================================================================
echo.

python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python 3 is required to run the SQL Query Runner.
    pause
    exit /b 1
)

powershell -NoProfile -Command "Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -eq 5055 } | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }" >nul 2>&1
timeout /t 1 /nobreak >nul

echo Starting SQL Query Runner on http://localhost:5055 ...
cd /d "%~dp0sql-test-client"
start http://localhost:5055
python server.py

pause
