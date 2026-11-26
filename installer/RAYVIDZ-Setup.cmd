@echo off
setlocal
set "INSTALLER_DIR=%~dp0"
if exist "%INSTALLER_DIR%RAYVIDZ-Setup.exe" (
  start "" "%INSTALLER_DIR%RAYVIDZ-Setup.exe"
  exit /b 0
)
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%INSTALLER_DIR%RAYVIDZ-Setup.ps1"
endlocal
