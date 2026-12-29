@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 -m pip install -r requirements-local.txt
) else (
  python -m pip install -r requirements-local.txt
)
pause
