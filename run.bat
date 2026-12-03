@echo off
REM ShiftCall one-command start for Windows.   run.bat        (start the app)
REM                                            run.bat test   (run the test suite)
REM Needs Python 3.11+ (python.org, "Add to PATH" ticked) and Node.js 20.19+ for the web UI build.
setlocal
set "ROOT=%~dp0"
cd /d "%ROOT%backend"

if not exist .venv (
  echo [ShiftCall] Creating virtual environment...
  python -m venv .venv || goto :err
)
call .venv\Scripts\activate.bat

REM Re-install only when requirements.txt changes
fc /b requirements.txt .venv\.req_installed >nul 2>&1
if errorlevel 1 (
  echo [ShiftCall] Installing Python packages ^(first run takes a few minutes^)...
  python -m pip install --upgrade pip >nul
  pip install -r requirements.txt || goto :err
  copy /y requirements.txt .venv\.req_installed >nul
)

if not exist "%ROOT%.env" (
  copy "%ROOT%.env.example" "%ROOT%.env" >nul
  echo [ShiftCall] Created .env from .env.example ^(demo mode; add keys later if you want^).
)

if /i "%~1"=="test" (
  python -m pytest -q
  goto :eof
)

if exist "%ROOT%frontend\package.json" if not exist "%ROOT%frontend\dist\index.html" (
  where npm >nul 2>&1
  if errorlevel 1 (
    echo [ShiftCall] Node.js not found: the API will run, but install Node 20.19+ to build the web UI.
  ) else (
    echo [ShiftCall] Building the web UI...
    pushd "%ROOT%frontend"
    call npm ci || goto :err
    call npm run build || goto :err
    popd
  )
)

echo.
echo [ShiftCall] Starting on http://localhost:8000  (Ctrl+C to stop)
start "" http://localhost:8000
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
goto :eof

:err
echo [ShiftCall] Setup failed - see the message above.
pause
exit /b 1
