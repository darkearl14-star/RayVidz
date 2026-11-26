param(
  [string]$HostAddress,
  [int]$Port
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

$SettingsPath = Join-Path $ProjectRoot 'rayvidz-settings.json'
$Settings = $null
if (Test-Path -LiteralPath $SettingsPath) {
  try { $Settings = Get-Content -LiteralPath $SettingsPath -Raw | ConvertFrom-Json }
  catch { throw "RAYVIDZ settings are invalid: $($_.Exception.Message)" }
}

if (-not $PSBoundParameters.ContainsKey('HostAddress')) {
  if ($env:RAYVIDZ_HOST) { $HostAddress = $env:RAYVIDZ_HOST }
  elseif ($Settings -and $Settings.BindHost) { $HostAddress = [string]$Settings.BindHost }
  else { $HostAddress = '127.0.0.1' }
}
if (-not $PSBoundParameters.ContainsKey('Port') -or $Port -lt 1) {
  if ($env:RAYVIDZ_PORT) { $Port = [int]$env:RAYVIDZ_PORT }
  elseif ($Settings -and $Settings.Port) { $Port = [int]$Settings.Port }
  else { $Port = 8000 }
}

if ($Settings) {
  if (-not $env:RAYVIDZ_DATA_DIR -and $Settings.DataDir) { $env:RAYVIDZ_DATA_DIR = [string]$Settings.DataDir }
  if (-not $env:BLENDER_PATH -and $Settings.BlenderPath) { $env:BLENDER_PATH = [string]$Settings.BlenderPath }
  if (-not $env:FFMPEG_PATH -and $Settings.FfmpegPath) { $env:FFMPEG_PATH = [string]$Settings.FfmpegPath }
  if (-not $env:FFPROBE_PATH -and $Settings.FfprobePath) { $env:FFPROBE_PATH = [string]$Settings.FfprobePath }
  if (-not $env:KOKORO_MODEL -and $Settings.KokoroModel) { $env:KOKORO_MODEL = [string]$Settings.KokoroModel }
  if (-not $env:KOKORO_VOICES -and $Settings.KokoroVoices) { $env:KOKORO_VOICES = [string]$Settings.KokoroVoices }
  if (-not $env:RAYVIDZ_AUTH_TOKEN -and $Settings.AuthTokenProtected) {
    $secret = ConvertTo-SecureString -String ([string]$Settings.AuthTokenProtected)
    $credential = New-Object System.Management.Automation.PSCredential('rayvidz', $secret)
    $env:RAYVIDZ_AUTH_TOKEN = $credential.GetNetworkCredential().Password
  }
  if (-not $env:RAYVIDZ_AGENT_TOKEN -and $Settings.AgentTokenProtected) {
    $secret = ConvertTo-SecureString -String ([string]$Settings.AgentTokenProtected)
    $credential = New-Object System.Management.Automation.PSCredential('rayvidz-agent', $secret)
    $env:RAYVIDZ_AGENT_TOKEN = $credential.GetNetworkCredential().Password
  }
}

$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python)) {
  throw 'Project Python environment is missing. Run .\setup.ps1 first.'
}

if (-not $env:FFMPEG_PATH -or -not (Test-Path -LiteralPath $env:FFMPEG_PATH)) {
  $FfmpegCommand = Get-Command ffmpeg -ErrorAction SilentlyContinue
  if ($FfmpegCommand) {
    $env:FFMPEG_PATH = $FfmpegCommand.Source
  } else {
    $PackageRoot = Get-ChildItem -Path "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Directory -Filter 'Gyan.FFmpeg*' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($PackageRoot) {
      $BuildRoot = Get-ChildItem -LiteralPath $PackageRoot.FullName -Directory -Filter 'ffmpeg-*' -ErrorAction SilentlyContinue | Select-Object -First 1
      if ($BuildRoot) { $env:FFMPEG_PATH = Join-Path $BuildRoot.FullName 'bin\ffmpeg.exe' }
    }
  }
}

if (-not $env:FFPROBE_PATH -or -not (Test-Path -LiteralPath $env:FFPROBE_PATH)) {
  if ($env:FFMPEG_PATH) { $env:FFPROBE_PATH = Join-Path (Split-Path -Parent $env:FFMPEG_PATH) 'ffprobe.exe' }
}

$IsLocalHost = $HostAddress -in @('127.0.0.1', 'localhost', '::1')
if (-not $IsLocalHost -and [string]::IsNullOrWhiteSpace($env:RAYVIDZ_AUTH_TOKEN)) {
  throw 'LAN access requires authentication. Set RAYVIDZ_AUTH_TOKEN to a long random secret before starting.'
}

$BrowserHost = if ($HostAddress -in @('0.0.0.0', '::')) { '127.0.0.1' } else { $HostAddress }
$env:RAYVIDZ_HOST = $HostAddress
$Url = "http://${BrowserHost}:$Port"
Write-Host "RAYVIDZ is starting at $Url" -ForegroundColor Green
Write-Host 'Press Ctrl+C to stop. Project media and exports are stored in .\data.' -ForegroundColor DarkGray
if ($env:RAYVIDZ_OPEN_BROWSER -ne '0') { Start-Process $Url }

& $Python -m uvicorn backend.main:app --host $HostAddress --port $Port
