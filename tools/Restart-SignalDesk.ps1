param([switch]$Authorized,[switch]$HoldDelivery)
$ErrorActionPreference = 'Stop'
if (-not $Authorized) { throw 'Restart requires explicit user authorization. No process was changed.' }
$opsRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$opsPython = Join-Path $opsRoot '.venv/Scripts/python.exe'
$lease = Join-Path $opsRoot 'runtime/restart-lease.json'
@{expires_at=([DateTimeOffset]::UtcNow.ToUnixTimeSeconds()+180);origin='authorized_restart';pid=$PID} | ConvertTo-Json | Set-Content -LiteralPath $lease -Encoding UTF8
Push-Location $opsRoot
try {
    & (Join-Path $PSScriptRoot 'Stop-SignalDesk.ps1') -PreserveIntent
    & (Join-Path $PSScriptRoot 'Start-SignalDesk.ps1') -PreserveControls -HoldDelivery:$HoldDelivery
    Write-Output 'Controlled restart complete. Operating intent, preferences and delivery receipts retained.'
} finally { Remove-Item -LiteralPath $lease -ErrorAction SilentlyContinue; Pop-Location }
