@echo off
title ClipMaster
cd /d "%~dp0"

where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo FFmpeg was not found. Install it with:  winget install ffmpeg
  echo Then close this window and double-click ClipMaster.bat again.
  pause
  exit /b 1
)

for %%A in (requirements.txt) do set "REQ=%%~tA"

if not exist ".venv\Scripts\python.exe" (
  echo First run: setting up ClipMaster. This takes a few minutes, only once...
  python -m venv .venv
  if errorlevel 1 (
    echo Python was not found. Install Python 3.10+ from python.org and tick "Add python.exe to PATH".
    pause
    exit /b 1
  )
)

set "LAST="
if exist ".venv\.deps_ok" set /p LAST=<".venv\.deps_ok"
if not "%LAST%"=="%REQ%" (
  echo Installing / updating ClipMaster's components...
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  ".venv\Scripts\python.exe" -m pip install --upgrade "yt-dlp[default]"
  if errorlevel 1 (
    echo Install failed - see the messages above.
    pause
    exit /b 1
  )
  >".venv\.deps_ok" echo %REQ%
)

echo.
echo Starting ClipMaster... it will open in your browser.
echo Keep this window open while you use it. Close it to quit.
".venv\Scripts\python.exe" app.py
pause
