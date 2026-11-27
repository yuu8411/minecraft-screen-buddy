@echo off
setlocal
cd /d "%~dp0"
set "VENV_PY=%~dp0.venv\Scripts\python.exe"

if not exist "%VENV_PY%" (
    where py >nul 2>nul
    if errorlevel 1 goto :python_missing
    py -3 -m venv "%~dp0.venv"
    if errorlevel 1 goto :failed
)

"%VENV_PY%" -c "import mss, requests" >nul 2>nul
if errorlevel 1 (
    echo Installing required packages. This may take a few minutes...
    "%VENV_PY%" -m pip install -r "%~dp0requirements.txt"
    if errorlevel 1 goto :failed
)

"%VENV_PY%" "%~dp0main.py"
if errorlevel 1 goto :failed
exit /b 0

:python_missing
echo Python 3 is required. Install Python 3.10 or later, then try again.
goto :failed

:failed
echo.
echo Minecraft Screen Buddy could not start. Check the message above.
pause
exit /b 1
