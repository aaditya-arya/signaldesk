param()
. (Join-Path $PSScriptRoot 'Aws-Common.ps1')
$helper = Join-Path $script:AwsRoot 'deploy/linux/deployment.py'
$digest = (Get-FileHash -LiteralPath $helper -Algorithm SHA256).Hash.ToLowerInvariant()
$remote = "/tmp/signaldesk-deployment-$($digest.Substring(0,16)).py"
Confirm-RemoteFile -LocalPath $helper -RemotePath $remote -TransferIfMissing | Out-Null
$result = Invoke-AwsSsh "sudo -n python3 $remote rollback"
$result -join "`n"
