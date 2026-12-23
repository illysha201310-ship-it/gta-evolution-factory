@echo off
REM Autonomous mode: executes queued tasks with the Claude CLI. Requires one-time "claude login".
cd /d "%~dp0"
python company.py health
python company.py kill off
python company.py run --loop
