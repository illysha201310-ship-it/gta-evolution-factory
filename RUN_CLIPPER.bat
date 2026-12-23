@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo GTA Evolution: clipper + HQ + Telegram assistant (auto-restart, low priority). Close this window to stop.
set PYTHONIOENCODING=utf-8
start "" http://127.0.0.1:8777/
start "" /belownormal /b python -m clipper.supervisor
pause
