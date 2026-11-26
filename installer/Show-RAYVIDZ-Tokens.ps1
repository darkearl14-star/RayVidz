param([Parameter(Mandatory = $true)][string]$InstallRoot)

$settingsPath = Join-Path ([System.IO.Path]::GetFullPath($InstallRoot)) 'rayvidz-settings.json'
if (-not (Test-Path -LiteralPath $settingsPath)) { throw 'RAYVIDZ settings were not found.' }
$settings = Get-Content -LiteralPath $settingsPath -Raw | ConvertFrom-Json

function Reveal-Token([string]$ProtectedValue) {
  if ([string]::IsNullOrWhiteSpace($ProtectedValue)) { return '' }
  $secure = ConvertTo-SecureString -String $ProtectedValue
  $credential = New-Object System.Management.Automation.PSCredential('rayvidz', $secure)
  return $credential.GetNetworkCredential().Password
}

if (-not $settings.RemoteAccessEnabled) { throw 'Network access was not enabled during setup.' }
Write-Output ('Browser access token: ' + (Reveal-Token $settings.AuthTokenProtected))
Write-Output ('Agent API token: ' + (Reveal-Token $settings.AgentTokenProtected))
