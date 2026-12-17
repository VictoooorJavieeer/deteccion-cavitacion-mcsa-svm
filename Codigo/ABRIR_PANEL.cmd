@echo off
cd /d "%~dp0"
"C:\Users\franc\AppData\Local\Programs\Python\Python312\python.exe" scripts\panel_tiempo_real.py
if errorlevel 1 pause
