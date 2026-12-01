@echo off
rem Double-click on Windows to open the research site builder in your browser.
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 app.py
) else (
  where python >nul 2>nul
  if errorlevel 1 (
    echo Python 3 was not found. Install it from https://www.python.org/downloads/ and try again.
  ) else (
    python app.py
  )
)
pause
