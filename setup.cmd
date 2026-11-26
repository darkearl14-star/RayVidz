@echo off
setlocal EnableExtensions EnableDelayedExpansion
set "PROJECT_ROOT=%~dp0"
cd /d "%PROJECT_ROOT%"

call "%PROJECT_ROOT%installer\RAYVIDZ-Setup.cmd"
exit /b %errorlevel%
endlocal
