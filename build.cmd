@echo off
setlocal EnableExtensions EnableDelayedExpansion
set "PROJECT_ROOT=%~dp0"
set "NODE_HOME="
for /d %%D in ("%LOCALAPPDATA%\Microsoft\WinGet\Packages\OpenJS.NodeJS.LTS_*\node-v*") do if exist "%%~fD\node.exe" set "NODE_HOME=%%~fD"

if not defined NODE_HOME (
  echo Node.js LTS was not found in the current user's WinGet packages.
  exit /b 1
)
set "PATH=%NODE_HOME%;%PATH%"
cd /d "%PROJECT_ROOT%frontend"
if not exist node_modules call "%NODE_HOME%\npm.cmd" install --no-audit --no-fund
if errorlevel 1 exit /b 1
call "%NODE_HOME%\npm.cmd" run build
if errorlevel 1 exit /b 1
endlocal
