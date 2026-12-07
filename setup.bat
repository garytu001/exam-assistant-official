@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
where py >nul 2>&1
if errorlevel 1 goto usepython
py -3 -m venv .venv
if errorlevel 1 goto failed
goto install
:usepython
python -m venv .venv
if errorlevel 1 goto failed
:install
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -c "from pypdf import PdfReader; from docx import Document; import tkinter; print('Setup OK')"
if errorlevel 1 goto failed
pause
exit /b 0
:failed
echo Setup failed. Check Python 3.10+ and internet access.
pause
exit /b 1
