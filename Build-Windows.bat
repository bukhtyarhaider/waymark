@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  python build.py windows
) else (
  py -3 build.py windows
)
if errorlevel 1 (
  echo Build failed. Check Python 3.12 with Tkinter and the messages above.
  pause
  exit /b 1
)
start "" explorer "%CD%\build"
