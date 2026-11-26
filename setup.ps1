$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

$Python = Get-Command python -ErrorAction SilentlyContinue
if (-not $Python -or $Python.Source -like '*WindowsApps*') {
  $PythonCandidates = @(
    "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
    "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe"
  )
  $PythonPath = $PythonCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
  if (-not $PythonPath) { throw 'Install Python 3.12 or 3.13 for your Windows user, then run setup.ps1 again.' }
} else {
  $PythonPath = $Python.Source
}

if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) { & $PythonPath -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Python dependency installation failed.' }

& .\build.ps1
if ($LASTEXITCODE -ne 0) { throw 'Frontend setup or build failed.' }
Write-Host 'RAYVIDZ setup is ready. Start it with .\start.ps1' -ForegroundColor Green
