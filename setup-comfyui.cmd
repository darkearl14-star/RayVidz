@echo off
cd /d "%~dp0"
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\install_local_i2v.py"
if errorlevel 1 exit /b %errorlevel%
pause
