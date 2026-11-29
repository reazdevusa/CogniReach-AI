@echo off
title Stopping CogniReach AI Engine Suite
cd /d %~dp0

echo Terminating API, workers, beat, and frontend...
taskkill /FI "WINDOWTITLE eq CogniReach API*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq CogniReach Workers*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq CogniReach Beat*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq CogniReach Frontend*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq CogniReach Stripe*" /T /F >nul 2>&1

:: Fallback 1: services launched as Windows Terminal tabs have no window
:: titles — kill any process whose command line points into this project.
powershell -NoProfile -Command "$ppid=(Get-CimInstance Win32_Process -Filter ('ProcessId='+$PID)).ParentProcessId; Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.ProcessId -ne $ppid -and $_.CommandLine -and $_.CommandLine.Contains('CogniReach AI') } | ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force } catch {} }" >nul 2>&1
taskkill /IM stripe.exe /F >nul 2>&1

:: Fallback 2: kill stragglers holding the ports
taskkill /IM celery.exe /F >nul 2>&1
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":8010 .*LISTENING"') do taskkill /PID %%p /F >nul 2>&1
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":3000 .*LISTENING"') do taskkill /PID %%p /F >nul 2>&1

echo Stopping Docker containers...
docker info >nul 2>&1 && (docker compose down 2>nul || docker-compose down)

:: Docker Desktop itself is left running — other projects may depend on it.
:: Uncomment to quit it too:
:: taskkill /IM "Docker Desktop.exe" /F >nul 2>&1

echo All CogniReach AI services have been safely stopped.
pause
