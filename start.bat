@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto fallback
".venv\Scripts\python.exe" exam.py
if errorlevel 1 pause
exit /b
:fallback
python exam.py
if errorlevel 1 pause
