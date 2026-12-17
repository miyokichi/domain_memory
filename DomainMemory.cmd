@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -I -B -X utf8 scripts\business.py --gui
) else (
  py -3 -I -B -X utf8 scripts\business.py --gui
)
if errorlevel 1 pause
