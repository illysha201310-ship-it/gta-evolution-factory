@echo off
rem Автозапуск фабрики GTA Evolution (задача Windows «GTA Evolution Factory», при входе в систему)
chcp 65001 >nul
cd /d "%~dp0"
timeout /t 60 /nobreak >nul
rem не запускаем вторую копию, если фабрика уже работает
"C:\Python310\python.exe" -c "import psutil,sys; sys.exit(1 if any((p.info['cmdline'] or [''])[1:3]==['-m','clipper.supervisor'] for p in psutil.process_iter(['cmdline'])) else 0)"
if errorlevel 1 exit /b 0
start "" /b "C:\Python310\pythonw.exe" -m clipper.supervisor
