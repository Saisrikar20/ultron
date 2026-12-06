@echo off
cd /d "%~dp0"
start "Ultron OS HUD" /min .\.venv\Scripts\python.exe agent.py --web --no-browser --port 8768
timeout /t 2 /nobreak >nul
start "" "http://127.0.0.1:8768"
