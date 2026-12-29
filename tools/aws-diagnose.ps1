param()
. (Join-Path $PSScriptRoot 'Aws-Common.ps1')
$helper = Join-Path $script:AwsRoot 'deploy/linux/diagnose-readonly.py'
$digest = (Get-FileHash -LiteralPath $helper -Algorithm SHA256).Hash.ToLowerInvariant()
$remote = "/tmp/signaldesk-diagnose-$($digest.Substring(0,16)).py"
Confirm-RemoteFile -LocalPath $helper -RemotePath $remote -TransferIfMissing | Out-Null
$lines = Invoke-AwsSsh "sudo -n python3 $remote --root /opt/signaldesk"
$text = $lines -join "`n"
$result = $text | ConvertFrom-Json
$result | ConvertTo-Json -Depth 12
