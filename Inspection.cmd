@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -B -X utf8 scripts\little_agent_chat.py --gui --pick
) else (
  py -3 -B -X utf8 scripts\little_agent_chat.py --gui --pick
)
if errorlevel 1 pause
