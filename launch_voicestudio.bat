@echo off
cd /d "%~dp0"
start "VoiceStudio Backend" /min .\.venv\Scripts\python.exe voicestudio_web.py --no-browser --port 3900
timeout /t 1 /nobreak >nul
start "" "http://127.0.0.1:3900"
