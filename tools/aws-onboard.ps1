param(
    [ValidateSet('Prepare','Verify','Diagnose','Deploy','Rollback','Dashboard','Status')]
    [string]$Action = 'Prepare',
    [switch]$ImportHistorical
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$private = Join-Path $root 'deploy/private'
if ($Action -eq 'Prepare') {
    New-Item -ItemType Directory -Path $private -Force | Out-Null
    $config = Join-Path $private 'aws-connection.json'
    if (-not (Test-Path -LiteralPath $config)) {
        Copy-Item -LiteralPath (Join-Path $root 'deploy/aws-connection.example.json') -Destination $config
    }
    $tailscale = Get-Command tailscale.exe -ErrorAction SilentlyContinue
    [pscustomobject]@{
        PrivateConfig = $config
        TailscaleInstalled = [bool]$tailscale
        Next = 'Set the existing server tailnet DNS name, SSH user, PEM path and pinned known_hosts path in the private config. Run winget search Tailscale if the Windows client is absent. Configure tailnet Serve separately after reviewing PRIVATE_ACCESS_SETUP.md.'
        RemoteChanged = $false
    } | Format-List
    return
}
. (Join-Path $PSScriptRoot 'Aws-Common.ps1')
if ($Action -eq 'Verify') {
    $settings = Get-AwsSettings
    $tailnetHost = $settings.host -match '\.ts\.net$'
    if (-not $tailnetHost) { throw 'Private onboarding requires a Tailscale .ts.net host in aws-connection.json.' }
    $tailscale = Get-Command tailscale.exe -ErrorAction SilentlyContinue
    if (-not $tailscale) { throw 'Tailscale Windows client is missing; run winget search Tailscale.' }
    & tailscale.exe status --json | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Tailscale client is not connected.' }
    $config = Get-AwsSshConfig
    & ssh.exe -F $config signaldesk-aws 'printf signaldesk-private-ssh-ok'
    if ($LASTEXITCODE -ne 0) { throw 'Pinned private SSH connection failed.' }
    return
}
switch ($Action) {
    'Diagnose' { & (Join-Path $PSScriptRoot 'aws-diagnose.ps1') }
    'Deploy' { & (Join-Path $PSScriptRoot 'aws-deploy.ps1') -ImportHistorical:$ImportHistorical }
    'Rollback' { & (Join-Path $PSScriptRoot 'aws-rollback.ps1') }
    'Dashboard' { & (Join-Path $PSScriptRoot 'aws-dashboard.ps1') }
    'Status' { & (Join-Path $PSScriptRoot 'aws-status.ps1') }
}
