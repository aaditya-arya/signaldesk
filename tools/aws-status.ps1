param()
. (Join-Path $PSScriptRoot 'Aws-Common.ps1')
$lines = Invoke-AwsSsh 'systemctl show signaldesk.service --property=ActiveState,SubState,MainPID,ExecMainStartTimestamp,NRestarts --no-pager'
$values = @{}
foreach ($line in $lines) {
    if ($line -match '^([^=]+)=(.*)$') { $values[$Matches[1]] = $Matches[2] }
}
$healthText = (Invoke-AwsSsh 'curl --silent --max-time 3 http://127.0.0.1:3000/api/health || true' | Out-String).Trim()
try { $health = $healthText | ConvertFrom-Json } catch { $health = @{ status = 'unavailable' } }
[pscustomobject]@{ Service = $values; Health = $health } | ConvertTo-Json -Depth 8
