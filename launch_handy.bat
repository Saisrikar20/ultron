@echo off
cd /d "%~dp0"
start "Handy Backend" /min .\.venv\Scripts\python.exe handy_web.py --no-browser --port 8769
timeout /t 1 /nobreak >nul
start "" "http://127.0.0.1:8769"
