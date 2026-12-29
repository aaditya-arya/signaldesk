param([ValidateRange(3000,3099)][int]$PreferredPort = 3000)
. (Join-Path $PSScriptRoot 'Aws-Common.ps1')
$settings = Get-AwsSettings
$config = Get-AwsSshConfig
$metaPath = Join-Path $script:AwsPrivate 'tunnel.json'
$meta = $null
if (Test-Path -LiteralPath $metaPath -PathType Leaf) {
    try { $meta = Get-Content -LiteralPath $metaPath -Raw | ConvertFrom-Json } catch { $meta = $null }
}
$chosen = $null
foreach ($port in @($PreferredPort) + @(3001..3010 | Where-Object { $_ -ne $PreferredPort })) {
    $listener = Get-NetTCPConnection -State Listen -LocalAddress 127.0.0.1 -LocalPort $port -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $listener) { $chosen = $port; break }
    $process = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)" -ErrorAction SilentlyContinue
    if ($process -and $process.Name -eq 'ssh.exe' -and $meta -and
        $meta.host -eq $settings.host -and [int]$meta.port -eq $port -and
        [int]$meta.pid -eq [int]$listener.OwningProcess -and
        $process.CommandLine -like "*127.0.0.1:$port`:127.0.0.1:3000*" -and
        $process.CommandLine -like '*signaldesk-aws*') {
        $chosen = $port
        break
    }
}
if (-not $chosen) { throw 'No available local port from 3000 to 3010.' }
$existing = Get-NetTCPConnection -State Listen -LocalAddress 127.0.0.1 -LocalPort $chosen -ErrorAction SilentlyContinue
if (-not $existing) {
    $ssh = (Get-Command ssh.exe).Source
    $args = "-N -F `"$config`" -L 127.0.0.1:$chosen`:127.0.0.1:3000 signaldesk-aws"
    $tunnel = Start-Process -FilePath $ssh -ArgumentList $args -WindowStyle Hidden -PassThru
    $ready = $false
    for ($i = 0; $i -lt 20; $i++) {
        Start-Sleep -Milliseconds 500
        if (Get-NetTCPConnection -State Listen -LocalAddress 127.0.0.1 -LocalPort $chosen -ErrorAction SilentlyContinue) {
            $ready = $true
            break
        }
        if ($tunnel.HasExited) { break }
    }
    if (-not $ready) { throw 'Private SSH tunnel did not open. Check the pinned host key and SSH connection.' }
    [pscustomobject]@{ host = $settings.host; port = $chosen; pid = $tunnel.Id } |
        ConvertTo-Json -Compress | Set-Content -LiteralPath $metaPath -Encoding UTF8
}
$url = "http://127.0.0.1:$chosen/#operations"
Start-Process $url
Write-Output "Private dashboard opened at $url"
