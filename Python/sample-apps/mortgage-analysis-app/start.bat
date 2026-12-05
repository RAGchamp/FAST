@echo off
rem Starts the Mortgage Application Analysis web app and opens it in the browser.
rem Close this window (or press Ctrl+C) to stop the server.

title Mortgage Application Analysis
cd /d "%~dp0"

set "URL=http://127.0.0.1:5050"

rem If the app is already running, just open it.
netstat -ano | findstr /r /c:"127.0.0.1:5050 .*LISTENING" >nul
if %errorlevel%==0 (
    echo Mortgage Application Analysis is already running at %URL%
    start "" "%URL%"
    ping -n 3 127.0.0.1 >nul
    exit /b 0
)

where python >nul 2>nul
if errorlevel 1 (
    echo Python was not found on the PATH. Install Python 3 or add it to the PATH.
    pause
    exit /b 1
)

rem Install any missing packages (quiet; does nothing when all are present).
python -c "import flask, pandas, numpy" 2>nul
if errorlevel 1 (
    echo Installing required packages...
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo Package installation failed.
        pause
        exit /b 1
    )
)

echo Starting Mortgage Application Analysis at %URL%
echo The database is created with 100 synthetic applicants on first run.
echo Close this window or press Ctrl+C to stop it.
echo.

rem Open the browser a few seconds after the server starts.
start "" /b cmd /c "ping -n 4 127.0.0.1 >nul & start "" "%URL%""

python app.py

echo.
echo The server has stopped.
pause
