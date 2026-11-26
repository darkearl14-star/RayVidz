$ErrorActionPreference = 'Stop'
$InstallerRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$SetupExe = Join-Path $InstallerRoot 'RAYVIDZ-Setup.exe'
if (-not (Test-Path -LiteralPath $SetupExe)) {
  & (Join-Path $InstallerRoot 'Build-SetupApp.ps1')
}
Start-Process -FilePath $SetupExe
