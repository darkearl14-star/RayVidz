$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Frontend = Join-Path $ProjectRoot 'frontend'
$Node = Get-Command node -ErrorAction SilentlyContinue
if ($Node) {
  $NodeRoot = Split-Path -Parent $Node.Source
} else {
  $PackageRoot = Get-ChildItem -Path "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Directory -Filter 'OpenJS.NodeJS.LTS*' -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $PackageRoot) { throw 'Node.js LTS was not found. Install it per user and run build.ps1 again.' }
  $NodeDir = Get-ChildItem -LiteralPath $PackageRoot.FullName -Directory -Filter 'node-v*' -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $NodeDir) { throw 'Node.js files are missing from the WinGet package.' }
  $NodeRoot = $NodeDir.FullName
}
$env:Path = "$NodeRoot;$env:Path"
Set-Location $Frontend
$Npm = Join-Path $NodeRoot 'npm.cmd'
if (-not (Test-Path -LiteralPath $Npm)) { $Npm = 'npm.cmd' }
if (-not (Test-Path -LiteralPath 'node_modules')) {
  & $Npm install --no-audit --no-fund
  if ($LASTEXITCODE -ne 0) { throw 'Frontend package installation failed.' }
}
& $Npm run build
if ($LASTEXITCODE -ne 0) { throw 'Frontend production build failed.' }
