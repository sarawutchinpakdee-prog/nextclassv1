@echo off
REM Next Class - one-click start (Windows). Double-click this file.
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul || (echo [Next Class] Python 3.11+ is required: https://www.python.org/downloads/ & pause & exit /b 1)
where npm >nul 2>nul || (echo [Next Class] Node.js 18+ is required: https://nodejs.org/ & pause & exit /b 1)

if not exist "backend\.venv\Scripts\python.exe" (
  echo [Next Class] Creating Python virtual environment...
  python -m venv backend\.venv || (pause & exit /b 1)
)
echo [Next Class] Checking backend packages...
"backend\.venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r backend\requirements.txt || (pause & exit /b 1)

if not exist "frontend\node_modules\.package-lock.json" (
  echo [Next Class] Installing frontend packages - first run only...
  pushd frontend & call npm install & popd
)

start "Next Class API (port 8000)" cmd /k "cd /d "%~dp0backend" && .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
start "Next Class Web (port 5173)" cmd /k "cd /d "%~dp0frontend" && npm run dev -- --host"
echo [Next Class] Starting... the browser opens in a few seconds.
timeout /t 8 /nobreak >nul
start "" http://localhost:5173
echo.
echo   Web:  http://localhost:5173
echo   API:  http://localhost:8000/docs
echo   Close the two server windows to stop Next Class.
