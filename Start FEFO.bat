@echo off
REM Double-click to open FEFO Morning Triage in your browser (Windows).
cd /d "%~dp0"
where py >nul 2>nul && (py -3 app.py) || (python app.py)
pause
