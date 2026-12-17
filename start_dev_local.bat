@echo off
title AuditRail - Fast Local Dev Launcher (No Docker Required)
color 0b

echo ===============================================================================
echo                 AuditRail Fast Local Development Launcher
echo       (Zero Docker Required - Uses Built-In H2 Engine ^& AWS Emulator)
echo ===============================================================================
echo.

echo  [0/2] Cleaning up any existing processes on ports 8080 and 5173...
powershell -NoProfile -Command "Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in 8080, 5173 } | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }" >nul 2>&1
timeout /t 2 /nobreak >nul

echo  [1/2] Starting Spring Boot Backend on http://localhost:8080 (Profile: dev)...
start "AuditRail-Backend" cmd /k "cd /d %~dp0backend && mvn spring-boot:run -Dspring-boot.run.profiles=dev"

echo  Waiting 12 seconds for backend to initialize database...
timeout /t 12 /nobreak >nul

echo.
echo  [2/2] Starting Frontend Console on http://localhost:5173...
if not exist "%~dp0frontend\node_modules" (
    echo  Installing frontend dependencies for first-time run...
    pushd "%~dp0frontend"
    call npm install
    popd
)
start "AuditRail-Frontend" cmd /k "cd /d %~dp0frontend && npm run dev"

echo.
echo ===============================================================================
echo   Pre-configured Default Accounts Available:
echo     1) Sandbox Test Bank (Connected to Test Clients on ports 5055 / 5050)
echo        Email:    admin@sandboxtestbank.com
echo        Password: Admin@AuditRail2026!
echo        API Key:  ar_live_admin-__IWkYasdhUhhYtU18jD3zVci2H6oZ7fJ
echo.
echo     2) Acme Global Logistics
echo        Email:    admin@acme-logistics.com
echo        Password: Admin@AuditRail2026!
echo.
echo     Launch SQL Runner: run launch_sql_runner.bat (http://localhost:5055)
echo     Launch Test Bank:  run launch_aarohi_bank.bat (http://localhost:5050)
echo ===============================================================================
echo.
echo Opening browser...
timeout /t 3 /nobreak >nul
start http://localhost:5173
pause
