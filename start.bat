@echo off
setlocal EnableDelayedExpansion
title CogniReach AI Engine Suite
cd /d %~dp0

set PY=backend\venv\Scripts\python.exe

rem  ===== toggles =====
rem  Stop other projects' Docker containers (knowledge-base etc.) before
rem  starting ours — frees CPU/RAM and host ports like :3000.
rem  Set to 0 to leave them running.
set STOP_OTHER_DOCKER=1

echo ============================================================
echo  CogniReach AI — starting services
echo ============================================================

:: ---- 1. Infrastructure (Docker) ----
echo [1/5] Checking Docker daemon...
call :ensure_docker
if errorlevel 1 (
    echo.
    echo  *** Docker Desktop did not start in time. ***
    echo  Continuing anyway — the dashboard works standalone,
    echo  but API calls will fail until Postgres is up.
    echo.
) else (
    call :stop_other_containers
    echo      Docker up — starting Postgres :5434, Redis :6380, Qdrant :6333...
    docker compose up -d postgres redis qdrant 2>nul
    if errorlevel 1 docker-compose up -d postgres redis qdrant
    rem give PG a few seconds to accept connections
    timeout /t 5 /nobreak >nul
)

:: ---- 2. Backend venv + deps ----
echo [2/5] Preparing Python environment...
cd backend
if not exist venv\Scripts\python.exe (
    echo      Creating venv...
    python -m venv venv
)
if not exist .env copy .env.example .env >nul

rem  python -m pip — pip.exe cannot upgrade itself on Windows
venv\Scripts\python.exe -m pip install --quiet --upgrade pip >nul 2>&1
rem  idempotent — repairs partial installs too
venv\Scripts\python.exe -m pip install --quiet -r requirements.txt
if errorlevel 1 (
    echo.
    echo  *** Dependency install FAILED. See error above. ***
    cd /d %~dp0
    pause
    exit /b 1
)

:: ---- 3. Database migrations ----
echo [3/5] Running Alembic migrations...
venv\Scripts\python.exe -c "import socket; s=socket.socket(); s.settimeout(2); s.connect(('localhost',5434)); s.close()" >nul 2>&1
if errorlevel 1 (
    echo      Postgres not reachable on :5434 — skipping migrations.
    echo      Start Docker Desktop, then re-run.
) else (
    venv\Scripts\python.exe -m alembic upgrade head
)

:: ---- 4+5. API + workers + beat + Stripe + frontend ----
echo [4/5] Starting FastAPI + Celery pipeline...
echo [5/5] Starting Next.js dashboard...

rem  Stripe webhook forwarder — required for local test payments to credit.
set STRIPE_SK=
for /f "usebackq delims=" %%a in (`venv\Scripts\python.exe -c "print(open('.env').read().split('STRIPE_SECRET_KEY=')[1].splitlines()[0].strip())" 2^>nul`) do set STRIPE_SK=%%a

rem  Prefer a single Windows Terminal window with one tab per service;
rem  fall back to separate windows when wt isn't installed.
where wt >nul 2>&1
if errorlevel 1 goto launch_windows

set WT=-d "%~dp0backend" --title "API" cmd /k "venv\Scripts\python -m uvicorn app.main:app --reload --port 8010"
set WT=%WT% ; new-tab -d "%~dp0backend" --title "Workers" cmd /k "venv\Scripts\python -m celery -A app.workers.celery_app:celery worker --loglevel=info --pool=solo -Q scraping,reasoning,dispatch,monitor"
set WT=%WT% ; new-tab -d "%~dp0backend" --title "Beat" cmd /k "venv\Scripts\python -m celery -A app.workers.celery_app:celery beat --loglevel=info"
set WT=%WT% ; new-tab -d "%~dp0frontend" --title "Frontend" cmd /k "npm run dev"
if defined STRIPE_SK set WT=%WT% ; new-tab -d "%~dp0backend" --title "Stripe" cmd /k "stripe listen --api-key %STRIPE_SK% --events checkout.session.completed,customer.subscription.created,customer.subscription.updated,customer.subscription.deleted,invoice.paid --forward-to localhost:8010/api/v1/webhooks/stripe"
start "CogniReach AI" wt %WT%
goto launch_done

:launch_windows
start "CogniReach API" cmd /k "cd /d %~dp0backend && venv\Scripts\python -m uvicorn app.main:app --reload --port 8010"
start "CogniReach Workers" cmd /k "cd /d %~dp0backend && venv\Scripts\python -m celery -A app.workers.celery_app:celery worker --loglevel=info --pool=solo -Q scraping,reasoning,dispatch,monitor"
start "CogniReach Beat" cmd /k "cd /d %~dp0backend && venv\Scripts\python -m celery -A app.workers.celery_app:celery beat --loglevel=info"
start "CogniReach Frontend" cmd /k "cd /d %~dp0frontend && npm run dev"
if defined STRIPE_SK if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\stripe.exe" (
    start "CogniReach Stripe" cmd /k ""%LOCALAPPDATA%\Microsoft\WinGet\Links\stripe.exe" listen --api-key %STRIPE_SK% --events checkout.session.completed,customer.subscription.created,customer.subscription.updated,customer.subscription.deleted,invoice.paid --forward-to localhost:8010/api/v1/webhooks/stripe"
)
:launch_done

cd /d %~dp0

rem  Wait for the frontend to come up, then open the dashboard
rem  in the default browser — no manual step needed.
start "" /min powershell -NoProfile -WindowStyle Hidden -Command "$ok=$false; for($i=0;$i -lt 60;$i++){ try { Invoke-WebRequest 'http://localhost:3000' -UseBasicParsing -TimeoutSec 30 | Out-Null; $ok=$true; break } catch { Start-Sleep 3 } }; if($ok){ Start-Process 'http://localhost:3000' }"

echo.
echo ============================================================
echo  All services launched:
echo    API        http://localhost:8010/api/docs
echo    Dashboard  http://localhost:3000  ^(opens automatically^)
echo ============================================================
pause
exit /b 0


:: ================================================================
::  Launch Docker Desktop if needed, then poll `docker info`
::  for up to ~2 minutes until the daemon answers.
:: ================================================================
:ensure_docker
docker info >nul 2>&1
if not errorlevel 1 exit /b 0

echo      Daemon not responding — launching Docker Desktop...
if exist "C:\Program Files\Docker\Docker\Docker Desktop.exe" (
    start "" "C:\Program Files\Docker\Docker\Docker Desktop.exe"
) else if exist "%LOCALAPPDATA%\Docker\Docker Desktop.exe" (
    start "" "%LOCALAPPDATA%\Docker\Docker Desktop.exe"
) else (
    echo      *** Docker Desktop executable not found — is it installed? ***
    exit /b 1
)

set /a _tries=0
:wait_docker
timeout /t 3 /nobreak >nul
docker info >nul 2>&1
if not errorlevel 1 (
    echo      Docker daemon is ready.
    exit /b 0
)
set /a _tries+=1
if !_tries! geq 40 exit /b 1
set /a _mod=_tries %% 5
if !_mod!==0 echo      still waiting for Docker daemon... (!_tries! x3s)
goto wait_docker


:: ================================================================
::  Stop containers belonging to OTHER Docker projects so they don't
::  hold host ports (:3000, :6379, :5433) or consume CPU/RAM.
::  Controlled by STOP_OTHER_DOCKER at the top of this file.
:: ================================================================
:stop_other_containers
if not "%STOP_OTHER_DOCKER%"=="1" exit /b 0
echo      Stopping non-CogniReach containers to free resources...
for /f %%c in ('docker ps --format "{{.Names}}" 2^>nul') do (
    echo %%c | findstr /i /b "cognireachai" >nul || docker stop %%c >nul 2>&1
)
exit /b 0
