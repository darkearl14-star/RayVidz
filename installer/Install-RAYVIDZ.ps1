param(
  [Parameter(Mandatory = $true)][string]$SourceRoot,
  [Parameter(Mandatory = $true)][string]$InstallRoot,
  [switch]$RemoteAccess,
  [switch]$InstallNarration
)

$ErrorActionPreference = 'Stop'
$SourceRoot = [System.IO.Path]::GetFullPath($SourceRoot)
$InstallRoot = [System.IO.Path]::GetFullPath($InstallRoot)
$LogRoot = Join-Path $env:LOCALAPPDATA 'RayVidz\installer'
$LogPath = Join-Path $LogRoot 'install.log'
New-Item -ItemType Directory -Force -Path $LogRoot | Out-Null

function Write-Log([string]$Message) {
  $line = "[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message
  Add-Content -LiteralPath $LogPath -Value $line -Encoding UTF8
  Write-Output $line
}

function Refresh-ProcessPath {
  $machinePath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
  $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
  $env:Path = @($machinePath, $userPath, $env:Path) -join ';'
}

function Get-Winget {
  $command = Get-Command winget.exe -ErrorAction SilentlyContinue
  if (-not $command) { throw 'Windows Package Manager (winget) is missing. Install or update App Installer from Microsoft Store, then rerun RAYVIDZ Setup.' }
  return $command.Source
}

function Install-WingetPackage([string]$Id, [string]$DisplayName) {
  $winget = Get-Winget
  Write-Log "Installing $DisplayName with Windows Package Manager ($Id)."
  & $winget install --exact --id $Id --accept-package-agreements --accept-source-agreements --disable-interactivity --silent
  if ($LASTEXITCODE -ne 0) { throw "$DisplayName installation failed (winget exit code $LASTEXITCODE). Rerun setup after resolving the package-manager error." }
  Refresh-ProcessPath
}

function Find-Python {
  $candidates = @(
    (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'),
    (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe')
  )
  foreach ($candidate in $candidates) {
    if (Test-Path -LiteralPath $candidate) { return $candidate }
  }
  $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
  if ($launcher) {
    foreach ($version in @('3.13', '3.12')) {
      $resolved = & $launcher.Source "-$version" -c 'import sys; print(sys.executable)' 2>$null
      if ($LASTEXITCODE -eq 0 -and $resolved -and (Test-Path -LiteralPath ([string]$resolved).Trim())) { return ([string]$resolved).Trim() }
    }
  }
  $python = Get-Command python.exe -ErrorAction SilentlyContinue
  if ($python -and $python.Source -notlike '*WindowsApps*') {
    $versionText = & $python.Source --version 2>&1 | Out-String
    if ($versionText -match 'Python 3\.(12|13)\.') { return $python.Source }
  }
  return $null
}

function Find-Node {
  $command = Get-Command node.exe -ErrorAction SilentlyContinue
  if ($command) {
    $version = & $command.Source --version 2>$null
    if ($LASTEXITCODE -eq 0 -and (Test-NodeVersion ([string]$version))) { return $command.Source }
  }
  $candidates = @(
    "$env:ProgramFiles\nodejs\node.exe",
    (Join-Path $env:LOCALAPPDATA 'Programs\nodejs\node.exe')
  )
  $packageRoot = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages'
  if (Test-Path -LiteralPath $packageRoot) {
    $packages = Get-ChildItem -LiteralPath $packageRoot -Directory -Filter 'OpenJS.NodeJS*' -ErrorAction SilentlyContinue
    foreach ($package in $packages) {
      $candidates += Get-ChildItem -LiteralPath $package.FullName -File -Filter 'node.exe' -Recurse -ErrorAction SilentlyContinue | ForEach-Object FullName
    }
  }
  foreach ($candidate in $candidates) {
    if (Test-Path -LiteralPath $candidate) {
      $version = & $candidate --version 2>$null
      if ($LASTEXITCODE -eq 0 -and (Test-NodeVersion ([string]$version))) { return $candidate }
    }
  }
  return $null
}

function Test-NodeVersion([string]$Version) {
  if ($Version -notmatch '^v?(\d+)\.(\d+)\.(\d+)') { return $false }
  $major = [int]$Matches[1]
  $minor = [int]$Matches[2]
  return ($major -gt 22) -or ($major -eq 22 -and $minor -ge 12) -or ($major -eq 20 -and $minor -ge 19)
}

function Find-Executable([string]$Name, [string[]]$Candidates = @()) {
  $command = Get-Command "$Name.exe" -ErrorAction SilentlyContinue
  if ($command) { return $command.Source }
  foreach ($candidate in $Candidates) {
    if ($candidate -and (Test-Path -LiteralPath $candidate)) { return $candidate }
  }
  return $null
}

function Find-Blender {
  $localCandidates = @(
    (Join-Path $InstallRoot 'tools\blender\blender.exe'),
    "$env:ProgramFiles\Blender Foundation\Blender\blender.exe",
    (Join-Path $env:LOCALAPPDATA 'Programs\Blender Foundation\Blender\blender.exe')
  )
  foreach ($candidate in $localCandidates) {
    if (Test-Path -LiteralPath $candidate) { return $candidate }
  }
  $bundledRoot = Join-Path $InstallRoot 'tools\blender'
  if (Test-Path -LiteralPath $bundledRoot) {
    $bundled = Get-ChildItem -LiteralPath $bundledRoot -Filter 'blender.exe' -File -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($bundled) { return $bundled.FullName }
  }
  return $null
}

function New-RandomToken {
  $bytes = New-Object byte[] 48
  $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
  try { $random.GetBytes($bytes) } finally { $random.Dispose() }
  return [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

function Protect-Token([string]$Token) {
  if ([string]::IsNullOrWhiteSpace($Token)) { return $null }
  return ConvertFrom-SecureString (ConvertTo-SecureString -String $Token -AsPlainText -Force)
}

function Copy-SourceDirectory([string]$RelativePath, [string[]]$Exclude = @()) {
  $source = Join-Path $SourceRoot $RelativePath
  if (-not (Test-Path -LiteralPath $source -PathType Container)) { throw "Required app folder is missing: $RelativePath" }
  $destination = Join-Path $InstallRoot $RelativePath
  New-Item -ItemType Directory -Force -Path $destination | Out-Null
  $robocopy = Join-Path $env:SystemRoot 'System32\robocopy.exe'
  $args = @($source, $destination, '/E', '/R:1', '/W:1', '/NFL', '/NDL', '/NJH', '/NJS', '/NP', '/XJ', '/XF', '*.pyc', '*.pyo')
  if ($Exclude.Count -gt 0) {
    $excludePaths = foreach ($name in $Exclude) {
      if ([System.IO.Path]::IsPathRooted($name)) { $name } else { Join-Path $source $name }
    }
    $args += '/XD'; $args += $excludePaths
  }
  & $robocopy @args | Out-Null
  $code = $LASTEXITCODE
  if ($code -ge 8) { throw "Could not copy $RelativePath (robocopy exit code $code)." }
}

try {
  if (-not (Test-Path -LiteralPath (Join-Path $SourceRoot 'backend\main.py'))) { throw 'The selected package folder is not a RAYVIDZ source package.' }
  if (-not (Test-Path -LiteralPath (Join-Path $SourceRoot 'requirements.txt'))) { throw 'requirements.txt is missing from the package.' }
  if (-not [Environment]::Is64BitOperatingSystem) { throw 'RAYVIDZ Setup requires 64-bit Windows.' }

  Write-Log "Installing RAYVIDZ from $SourceRoot to $InstallRoot."
  New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null
  $inPlace = [string]::Equals($SourceRoot.TrimEnd('\'), $InstallRoot.TrimEnd('\'), [System.StringComparison]::OrdinalIgnoreCase)
  if ($inPlace) {
    Write-Log 'Using the extracted package folder in place; existing files will be preserved.'
  } else {
    Copy-SourceDirectory 'backend' @('__pycache__', 'tests', '.pytest_cache')
    Copy-SourceDirectory 'frontend' @('node_modules', 'dist', '.vite')
    if (Test-Path -LiteralPath (Join-Path $SourceRoot 'scripts')) { Copy-SourceDirectory 'scripts' @('__pycache__') }
    if (Test-Path -LiteralPath (Join-Path $SourceRoot 'samples\mystery-doors')) { Copy-SourceDirectory 'samples\mystery-doors' @() }
    Copy-SourceDirectory 'installer' @()

    $rootFiles = @(
      'requirements.txt', 'requirements-tts-piper.txt', 'requirements-tts-kokoro.txt', 'README.md', 'PRODUCTION_PIPELINE.md',
      'ARCHITECTURE_AUDIT.md', 'ENVIRONMENT_AUDIT.md', 'KNOWN_ISSUES.md', 'CHANGELOG.md',
      'setup.ps1', 'start.ps1', 'start.cmd', 'build.ps1', 'build.cmd', 'pytest.ini'
    )
    foreach ($file in $rootFiles) {
      $sourceFile = Join-Path $SourceRoot $file
      if (Test-Path -LiteralPath $sourceFile -PathType Leaf) { Copy-Item -LiteralPath $sourceFile -Destination (Join-Path $InstallRoot $file) -Force }
    }

    $bundledBlender = Join-Path $SourceRoot 'tools\blender'
    if (Test-Path -LiteralPath $bundledBlender -PathType Container) {
      Write-Log 'Copying the packaged Blender worker.'
      New-Item -ItemType Directory -Force -Path (Join-Path $InstallRoot 'tools') | Out-Null
      $blenderTarget = Join-Path $InstallRoot 'tools\blender'
      New-Item -ItemType Directory -Force -Path $blenderTarget | Out-Null
      & (Join-Path $env:SystemRoot 'System32\robocopy.exe') $bundledBlender $blenderTarget /E /R:1 /W:1 /NFL /NDL /NJH /NJS /NP /XJ | Out-Null
      if ($LASTEXITCODE -ge 8) { throw 'Could not copy the bundled Blender worker.' }
    }
  }

  $python = Find-Python
  if (-not $python) {
    Install-WingetPackage 'Python.Python.3.13' 'Python 3.13 x64'
    $python = Find-Python
  }
  if (-not $python) { throw 'Python 3.12 or 3.13 x64 could not be found after installation.' }
  Write-Log "Using Python at $python."

  $node = Find-Node
  if (-not $node) {
    Install-WingetPackage 'OpenJS.NodeJS.LTS' 'Node.js LTS (20.19+ or 22.12+)'
    $node = Find-Node
  }
  if (-not $node) { throw 'Node.js 20.19+ or 22.12+ could not be found after installation.' }
  Write-Log "Using Node.js at $node."

  $ffmpeg = Find-Executable 'ffmpeg' @((Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links\ffmpeg.exe'))
  if (-not $ffmpeg) {
    Install-WingetPackage 'Gyan.FFmpeg' 'FFmpeg'
    $ffmpeg = Find-Executable 'ffmpeg' @((Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links\ffmpeg.exe'))
  }
  if (-not $ffmpeg) {
    $packages = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages'
    $ffmpegPackage = if (Test-Path -LiteralPath $packages) { Get-ChildItem -LiteralPath $packages -Directory -Filter 'Gyan.FFmpeg*' -ErrorAction SilentlyContinue | Select-Object -First 1 }
    if ($ffmpegPackage) { $binary = Get-ChildItem -LiteralPath $ffmpegPackage.FullName -File -Filter 'ffmpeg.exe' -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1; if ($binary) { $ffmpeg = $binary.FullName } }
  }
  if (-not $ffmpeg) { throw 'FFmpeg could not be found. Install Gyan.FFmpeg and rerun RAYVIDZ Setup.' }
  $ffprobe = Join-Path (Split-Path -Parent $ffmpeg) 'ffprobe.exe'
  if (-not (Test-Path -LiteralPath $ffprobe)) {
    $command = Get-Command ffprobe.exe -ErrorAction SilentlyContinue
    if ($command) { $ffprobe = $command.Source }
  }
  if (-not (Test-Path -LiteralPath $ffprobe)) { throw 'FFprobe was not found beside FFmpeg.' }
  Write-Log "Using FFmpeg at $ffmpeg."

  $blender = Find-Blender
  if (-not $blender) {
    Install-WingetPackage 'BlenderFoundation.Blender' 'Blender'
    $blender = Find-Blender
  }
  if (-not $blender) { throw 'Blender could not be found. Include tools\blender in the package or install Blender, then rerun setup.' }
  Write-Log "Using Blender at $blender."

  $venvPython = Join-Path $InstallRoot '.venv\Scripts\python.exe'
  if (-not (Test-Path -LiteralPath $venvPython)) {
    Write-Log 'Creating the isolated RAYVIDZ Python environment.'
    & $python -m venv (Join-Path $InstallRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the RAYVIDZ Python environment.' }
  }
  Write-Log 'Installing Python requirements.'
  & $venvPython -m pip install --upgrade pip
  if ($LASTEXITCODE -ne 0) { throw 'Could not upgrade pip.' }
  & $venvPython -m pip install -r (Join-Path $InstallRoot 'requirements.txt')
  if ($LASTEXITCODE -ne 0) { throw 'Python requirements could not be installed.' }

  $dataDir = Join-Path $env:LOCALAPPDATA 'RayVidz\data'
  New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
  $kokoroDir = Join-Path $dataDir 'models\kokoro'
  if ($InstallNarration) {
    Write-Log 'Installing the optional local Kokoro narration runtime.'
    $kokoroReq = Join-Path $InstallRoot 'requirements-tts-kokoro.txt'
    if (-not (Test-Path -LiteralPath $kokoroReq)) { throw 'requirements-tts-kokoro.txt is missing.' }
    & $venvPython -m pip install -r $kokoroReq
    if ($LASTEXITCODE -ne 0) { throw 'Kokoro narration runtime could not be installed.' }
    New-Item -ItemType Directory -Force -Path $kokoroDir | Out-Null

    $modelSource = Join-Path $SourceRoot 'data\models\kokoro\kokoro-v1.0.onnx'
    $voicesSource = Join-Path $SourceRoot 'data\models\kokoro\voices-v1.0.bin'
    $assets = @(
      @{ Source = $modelSource; Name = 'kokoro-v1.0.onnx'; Url = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/kokoro-v1.0.onnx'; Hash = 'beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a' },
      @{ Source = $voicesSource; Name = 'voices-v1.0.bin'; Url = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/voices-v1.0.bin'; Hash = 'bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d' }
    )
    foreach ($asset in $assets) {
      $destination = Join-Path $kokoroDir $asset.Name
      $currentHash = if (Test-Path -LiteralPath $destination) { (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant() } else { '' }
      if ($currentHash -eq $asset.Hash) { Write-Log "Verified existing Kokoro asset $($asset.Name)."; continue }
      if ($currentHash) { throw "Existing Kokoro asset $destination has a different SHA-256. It was left unchanged; move it aside and rerun setup to install the verified publisher copy." }

      $sourceHash = if (Test-Path -LiteralPath $asset.Source) { (Get-FileHash -LiteralPath $asset.Source -Algorithm SHA256).Hash.ToLowerInvariant() } else { '' }
      if ($sourceHash -eq $asset.Hash) {
        Copy-Item -LiteralPath $asset.Source -Destination $destination
      } else {
        $partial = "$destination.download-$PID"
        Write-Log "Downloading Kokoro asset $($asset.Name) from the upstream release."
        $previousProgressPreference = $ProgressPreference
        try {
          $ProgressPreference = 'SilentlyContinue'
          Invoke-WebRequest -Uri $asset.Url -OutFile $partial -UseBasicParsing
        } finally { $ProgressPreference = $previousProgressPreference }
        $downloadHash = (Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($downloadHash -ne $asset.Hash) { throw "SHA-256 verification failed for $($asset.Name); the file was not installed." }
        Move-Item -LiteralPath $partial -Destination $destination
      }
      $installedHash = (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant()
      if ($installedHash -ne $asset.Hash) { throw "SHA-256 verification failed for packaged Kokoro asset $($asset.Name)." }
    }
    Write-Log 'Kokoro model and voice assets are installed and checksum-verified.'
  }

  $npm = Join-Path (Split-Path -Parent $node) 'npm.cmd'
  if (-not (Test-Path -LiteralPath $npm)) { $npm = 'npm.cmd' }
  $frontend = Join-Path $InstallRoot 'frontend'
  Push-Location $frontend
  try {
    Write-Log 'Installing frontend requirements from package-lock.json.'
    if (Test-Path -LiteralPath (Join-Path $frontend 'package-lock.json')) { & $npm ci --no-audit --no-fund } else { & $npm install --no-audit --no-fund }
    if ($LASTEXITCODE -ne 0) { throw 'Frontend requirements could not be installed.' }
    Write-Log 'Building the RAYVIDZ interface.'
    & $npm run build
    if ($LASTEXITCODE -ne 0) { throw 'The RAYVIDZ interface could not be built.' }
  } finally { Pop-Location }

  $gpu = 'No NVIDIA GPU or driver was detected.'
  $nvidiaSmi = Find-Executable 'nvidia-smi' @('C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe')
  if ($nvidiaSmi) {
    $gpuOutput = & $nvidiaSmi --query-gpu=name,memory.total --format=csv,noheader 2>$null | Out-String
    if ($LASTEXITCODE -eq 0 -and $gpuOutput.Trim()) { $gpu = $gpuOutput.Trim() }
  }
  Write-Log "Graphics check: $gpu"

  New-Item -ItemType Directory -Force -Path $dataDir, (Join-Path $dataDir 'exports'), (Join-Path $dataDir 'media'), (Join-Path $dataDir 'temp') | Out-Null
  $authToken = if ($RemoteAccess) { New-RandomToken } else { $null }
  $agentToken = if ($RemoteAccess) { New-RandomToken } else { $null }
  $settings = [ordered]@{
    BindHost = if ($RemoteAccess) { '0.0.0.0' } else { '127.0.0.1' }
    Port = 8000
    DataDir = $dataDir
    BlenderPath = $blender
    FfmpegPath = $ffmpeg
    FfprobePath = $ffprobe
    KokoroModel = if ($InstallNarration) { Join-Path $kokoroDir 'kokoro-v1.0.onnx' } else { $null }
    KokoroVoices = if ($InstallNarration) { Join-Path $kokoroDir 'voices-v1.0.bin' } else { $null }
    AuthTokenProtected = Protect-Token $authToken
    AgentTokenProtected = Protect-Token $agentToken
    RemoteAccessEnabled = [bool]$RemoteAccess
  }
  $settingsPath = Join-Path $InstallRoot 'rayvidz-settings.json'
  $settings | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $settingsPath -Encoding UTF8

  $shortcutPath = Join-Path ([Environment]::GetFolderPath('Desktop')) 'RAYVIDZ.lnk'
  $shell = New-Object -ComObject WScript.Shell
  $shortcut = $shell.CreateShortcut($shortcutPath)
  $shortcut.TargetPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
  $shortcut.Arguments = '-NoLogo -NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $InstallRoot 'start.ps1') + '"'
  $shortcut.WorkingDirectory = $InstallRoot
  $shortcut.WindowStyle = 1
  $shortcut.Description = 'Start the local RAYVIDZ studio'
  $shortcut.Save()

  Write-Log 'RAYVIDZ setup completed.'
  Write-Log "Install folder: $InstallRoot"
  Write-Log "Data folder: $dataDir"
  Write-Log "GPU: $gpu"
  if ($RemoteAccess) { Write-Log 'Protected network access is enabled. Tokens are encrypted for this Windows user and are not written to the install log.' }
  Write-Log "RAYVIDZ is ready at http://127.0.0.1:8000"
  exit 0
} catch {
  Write-Log "SETUP FAILED: $($_.Exception.Message)"
  exit 1
}
