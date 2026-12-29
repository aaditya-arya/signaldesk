param([switch]$ImportHistorical)
. (Join-Path $PSScriptRoot 'Aws-Common.ps1')
Push-Location $script:AwsRoot
try {
    $testPython = Join-Path $script:AwsRoot 'tmp/aws-deploy-venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $testPython -PathType Leaf)) {
        py -3.14 -m venv 'tmp/aws-deploy-venv'
        if ($LASTEXITCODE -ne 0) { throw 'Python 3.14 isolated environment creation failed.' }
    }
    & $testPython -m pip install -r requirements.txt -r '2.0/requirements-dev.txt'
    if ($LASTEXITCODE -ne 0) { throw 'Declared dependency installation failed.' }
    & $testPython -m pytest tests/test_aws_diagnostics_phase11.py tests/test_commodity_bootstrap_isolation.py tests/test_deployment_phase11.py tests/test_unified_cloud.py tests/test_commodity_phase1.py tests/test_commodity.py tests/test_continuous_commodity.py tests/test_smartapi.py tests/test_smartapi_session.py tests/test_live_paper.py tests/test_commodity_investigation_focus.py tests/test_monday_market_validation.py tests/test_signaldesk_v2_comprehensive.py -q
    if ($LASTEXITCODE -ne 0) { throw 'Offline release tests failed; nothing transferred.' }
    npm ci
    if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency installation failed; nothing transferred.' }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed; nothing transferred.' }
    & $testPython -m tools.package_update
    if ($LASTEXITCODE -ne 0) { throw 'Selective packaging failed; nothing transferred.' }
    $archive = Join-Path $script:AwsRoot 'release/signaldesk-update.zip'
    & $testPython -m tools.verify_update $archive
    if ($LASTEXITCODE -ne 0) { throw 'Update manifest verification failed; nothing transferred.' }
    $sha = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
    $bytes = (Get-Item -LiteralPath $archive).Length
    $free = Get-AwsRemoteFreeBytes
    if ($free -lt (314572800 + 3 * $bytes)) { throw 'Remote free space is below initial transfer reserve; deployment stopped before transfer.' }
    $remoteArchive = "/tmp/signaldesk-update-$($sha.Substring(0,16)).zip"
    Confirm-RemoteFile -LocalPath $archive -RemotePath $remoteArchive -TransferIfMissing | Out-Null
    $helper = Join-Path $script:AwsRoot 'deploy/linux/deployment.py'
    $helperSha = (Get-FileHash -LiteralPath $helper -Algorithm SHA256).Hash.ToLowerInvariant()
    $remoteHelper = "/tmp/signaldesk-deployment-$($helperSha.Substring(0,16)).py"
    Confirm-RemoteFile -LocalPath $helper -RemotePath $remoteHelper -TransferIfMissing | Out-Null
    $result = Invoke-AwsSsh "sudo -n python3 $remoteHelper apply $remoteArchive $sha"
    $result -join "`n"
    if ($ImportHistorical) {
        $history = Join-Path $script:AwsRoot 'release/signaldesk-historical-knowledge.sqlite3'
        if (-not (Test-Path -LiteralPath $history -PathType Leaf)) { throw 'Selected historical export is missing. Code update completed; history was not imported.' }
        $historySha = (Get-FileHash -LiteralPath $history -Algorithm SHA256).Hash.ToLowerInvariant()
        $remoteHistory = "/tmp/signaldesk-history-$($historySha.Substring(0,16)).sqlite3"
        Confirm-RemoteFile -LocalPath $history -RemotePath $remoteHistory -TransferIfMissing | Out-Null
        $import = Invoke-AwsSsh "cd /opt/signaldesk && sudo -n -u signaldesk .venv/bin/python -m tools.import_retrospective --source $remoteHistory --expected-sha256 $historySha --apply"
        $import -join "`n"
    }
} finally {
    Pop-Location
}
