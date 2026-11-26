param([string]$OutputDirectory, [switch]$SkipBundledBlender)

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($OutputDirectory)) { $OutputDirectory = Join-Path $ProjectRoot 'release' }
$SetupBuild = Join-Path $PSScriptRoot 'Build-SetupApp.ps1'
& $SetupBuild
if ($LASTEXITCODE -ne 0) { throw 'The setup app build failed.' }

$packageName = 'RAYVIDZ-Windows-Setup'
$packageRoot = Join-Path $env:TEMP ($packageName + '-' + [guid]::NewGuid().ToString('N'))
$stage = Join-Path $packageRoot 'RAYVIDZ'
New-Item -ItemType Directory -Force -Path $stage | Out-Null

function Copy-PackageFolder([string]$RelativePath, [string[]]$Exclude = @()) {
  $source = Join-Path $ProjectRoot $RelativePath
  if (-not (Test-Path -LiteralPath $source -PathType Container)) { throw "Required package folder missing: $RelativePath" }
  $destination = Join-Path $stage $RelativePath
  New-Item -ItemType Directory -Force -Path $destination | Out-Null
  $args = @($source, $destination, '/E', '/R:1', '/W:1', '/NFL', '/NDL', '/NJH', '/NJS', '/NP', '/XJ', '/XF', '*.pyc', '*.pyo')
  if ($Exclude.Count -gt 0) {
    $excludePaths = foreach ($name in $Exclude) { Join-Path $source $name }
    $args += '/XD'; $args += $excludePaths
  }
  & (Join-Path $env:SystemRoot 'System32\robocopy.exe') @args | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "Could not stage $RelativePath (robocopy exit code $LASTEXITCODE)." }
}

try {
  Copy-PackageFolder 'backend' @('__pycache__', 'tests', '.pytest_cache')
  Copy-PackageFolder 'frontend' @('node_modules', 'dist', '.vite')
  Copy-PackageFolder 'scripts' @('__pycache__')
  Copy-PackageFolder 'installer' @()
  if (Test-Path -LiteralPath (Join-Path $ProjectRoot 'samples\mystery-doors')) { Copy-PackageFolder 'samples\mystery-doors' @() }

  if (-not $SkipBundledBlender -and (Test-Path -LiteralPath (Join-Path $ProjectRoot 'tools\blender'))) {
    Copy-PackageFolder 'tools\blender' @()
  }

  $rootFiles = @(
    'requirements.txt', 'requirements-tts-piper.txt', 'requirements-tts-kokoro.txt',
    'README.md', 'PRODUCTION_PIPELINE.md', 'ARCHITECTURE_AUDIT.md', 'ENVIRONMENT_AUDIT.md',
    'KNOWN_ISSUES.md', 'CHANGELOG.md', 'setup.ps1', 'setup.cmd', 'start.ps1', 'start.cmd',
    'build.ps1', 'build.cmd', 'pytest.ini'
  )
  foreach ($file in $rootFiles) {
    $source = Join-Path $ProjectRoot $file
    if (Test-Path -LiteralPath $source -PathType Leaf) { Copy-Item -LiteralPath $source -Destination (Join-Path $stage $file) }
  }

  foreach ($folder in @('data', 'data\exports', 'data\media', 'data\temp')) { New-Item -ItemType Directory -Force -Path (Join-Path $stage $folder) | Out-Null }
  foreach ($placeholder in @('data\exports\.gitkeep', 'data\media\.gitkeep', 'data\temp\.gitkeep')) { Set-Content -LiteralPath (Join-Path $stage $placeholder) -Value '' -Encoding ASCII }

  New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
  $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
  $archive = Join-Path $OutputDirectory "$packageName-$stamp.zip"
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  Write-Host 'Compressing the application package. The bundled Blender runtime makes this a large archive.' -ForegroundColor Yellow
  [System.IO.Compression.ZipFile]::CreateFromDirectory($stage, $archive, [System.IO.Compression.CompressionLevel]::Fastest, $false)
  $item = Get-Item -LiteralPath $archive
  Write-Host "Package created: $($item.FullName) ($([math]::Round($item.Length / 1MB, 1)) MB)" -ForegroundColor Green
} finally {
  if (Test-Path -LiteralPath $packageRoot) {
    $resolved = [System.IO.Path]::GetFullPath($packageRoot)
    $tempRoot = [System.IO.Path]::GetFullPath($env:TEMP).TrimEnd('\') + '\'
    if ($resolved.StartsWith($tempRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
      Remove-Item -LiteralPath $resolved -Recurse -Force -ErrorAction SilentlyContinue
    }
  }
}
