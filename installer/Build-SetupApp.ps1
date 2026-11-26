$ErrorActionPreference = 'Stop'
$InstallerRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Source = Join-Path $InstallerRoot 'RAYVIDZ-Setup.cs'
$Output = Join-Path $InstallerRoot 'RAYVIDZ-Setup.exe'
$CompilerCandidates = @(
  "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe",
  "$env:WINDIR\Microsoft.NET\Framework\v4.0.30319\csc.exe"
)
$Compiler = $CompilerCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $Compiler) { throw 'The .NET Framework C# compiler was not found on this PC.' }
if (-not (Test-Path -LiteralPath $Source)) { throw 'RAYVIDZ-Setup.cs is missing.' }
& $Compiler /nologo /target:winexe /optimize+ /out:$Output /reference:System.Windows.Forms.dll /reference:System.Drawing.dll $Source
if ($LASTEXITCODE -ne 0) { throw 'Could not compile the RAYVIDZ setup app.' }
Write-Host "Built $Output" -ForegroundColor Green
