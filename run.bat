@echo off
setlocal
cd /d "%~dp0"
title ClearLane server
echo.
echo  ClearLane - starting up. Keep this window open while you use the demo.
echo.

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY python --version >nul 2>nul && set "PY=python"
if not defined PY goto :nopython
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 goto :oldpython
for /f "delims=" %%v in ('%PY% --version') do echo  Using %%v

if exist ".venv\Scripts\python.exe" goto :install
echo  [1/3] Creating a virtual environment in .venv ...
%PY% -m venv .venv
if errorlevel 1 goto :fail

:install
echo  [2/3] Installing packages. The first time takes 2 to 5 minutes ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto :fail

echo.
echo  [3/3] Starting the server. Your browser opens at http://localhost:8000 when it is ready.
echo        Marshal phone page: http://YOUR-LAPTOP-IP:8000/marshal  (find the IP with: ipconfig)
echo        Press Ctrl+C in this window to stop.
echo.
if not exist ".env" copy ".env.example" ".env" >nul
set "CLEARLANE_OPEN=1"
set "PYTHONUNBUFFERED=1"
".venv\Scripts\python.exe" -m clearlane.server
if errorlevel 1 goto :fail
goto :eof

:nopython
echo  Python was not found.
echo  Install Python 3.10 or newer from https://www.python.org/downloads/
echo  and tick "Add python.exe to PATH" in the installer, then run run.bat again.
goto :end

:oldpython
echo  Your Python is older than 3.10. Install 3.10 or newer from https://www.python.org/downloads/
goto :end

:fail
echo.
echo  Something went wrong. Copy the messages above and send them to the team.

:end
echo.
pause
