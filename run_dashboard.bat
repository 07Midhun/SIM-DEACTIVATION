@echo off
cd /d "%~dp0"

if not exist ".env" (
    echo .env file not found. Creating from .env.example...
    copy /Y ".env.example" ".env"
    echo.
    echo Please edit .env with your mailbox and app password, then run again.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found.
    echo Run: python -m venv .venv
    echo Then: .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

echo Stopping any old server on port 5000 or 5050...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr :5000 ^| findstr LISTENING') do taskkill /F /PID %%a >nul 2>&1
for /f "tokens=5" %%a in ('netstat -ano ^| findstr :5050 ^| findstr LISTENING') do taskkill /F /PID %%a >nul 2>&1

echo Installing/updating dependencies...
".venv\Scripts\pip.exe" install -q waitress

echo.
echo ============================================
echo  SIM Deactivation Dashboard
echo ============================================
echo.
echo  URL: http://127.0.0.1:5050
echo  Keep this window OPEN
echo  Click Refresh Now on the page to scan Gmail
echo.
echo  Press Ctrl+C to stop
echo ============================================
echo.

start "" cmd /c "timeout /t 4 >nul && start http://127.0.0.1:5050/ping && start http://127.0.0.1:5050/"

".venv\Scripts\python.exe" app.py
