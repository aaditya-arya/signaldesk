Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$script:AwsRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$script:AwsPrivate = Join-Path $script:AwsRoot 'deploy/private'

function Get-AwsSettings {
    $path = Join-Path $script:AwsPrivate 'aws-connection.json'
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Create $path from deploy/aws-connection.example.json first."
    }
    $value = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
    if ($value.host -notmatch '^[A-Za-z0-9][A-Za-z0-9.-]{0,252}$') { throw 'Invalid AWS host in private config.' }
    if ($value.user -notmatch '^[A-Za-z_][A-Za-z0-9_-]{0,31}$') { throw 'Invalid SSH user in private config.' }
    foreach ($key in @('pem_path', 'known_hosts_path')) {
        if (-not $value.$key -or -not (Test-Path -LiteralPath $value.$key -PathType Leaf)) {
            throw "Missing $key file specified by private config."
        }
        $value.$key = (Resolve-Path -LiteralPath $value.$key).Path
    }
    return $value
}

function Get-AwsSshConfig {
    $settings = Get-AwsSettings
    New-Item -ItemType Directory -Path $script:AwsPrivate -Force | Out-Null
    $path = Join-Path $script:AwsPrivate 'ssh_config'
    $pem = $settings.pem_path.Replace('\', '/')
    $known = $settings.known_hosts_path.Replace('\', '/')
    # Paths are quoted for OpenSSH config. No private-key bytes are read.
    $body = @(
        'Host signaldesk-aws',
        "    HostName $($settings.host)",
        "    User $($settings.user)",
        "    IdentityFile `"$pem`"",
        "    UserKnownHostsFile `"$known`"",
        '    StrictHostKeyChecking yes',
        '    BatchMode yes',
        '    IdentitiesOnly yes',
        '    ServerAliveInterval 15',
        '    ServerAliveCountMax 3'
    ) -join "`n"
    [System.IO.File]::WriteAllText($path, $body + "`n", [System.Text.Encoding]::ASCII)
    return $path
}

function Invoke-AwsSsh {
    param([Parameter(Mandatory)][string]$Command)
    $config = Get-AwsSshConfig
    $output = & ssh.exe -F $config signaldesk-aws $Command 2>&1
    if ($LASTEXITCODE -ne 0) { throw "SSH command failed (exit $LASTEXITCODE): $($output -join ' ')" }
    return $output
}

function Copy-ToAws {
    param([Parameter(Mandatory)][string]$LocalPath,
          [Parameter(Mandatory)][string]$RemotePath)
    if ($RemotePath -notmatch '^/tmp/[A-Za-z0-9_.-]+$') { throw 'Only fixed /tmp transfer paths are allowed.' }
    $config = Get-AwsSshConfig
    & scp.exe -q -F $config -- $LocalPath "signaldesk-aws`:$RemotePath"
    if ($LASTEXITCODE -ne 0) { throw "SCP transfer failed (exit $LASTEXITCODE)." }
}

function Confirm-RemoteFile {
    param([Parameter(Mandatory)][string]$LocalPath,
          [Parameter(Mandatory)][string]$RemotePath,
          [switch]$TransferIfMissing)
    if ($RemotePath -notmatch '^/tmp/[A-Za-z0-9_.-]+$') { throw 'Unsafe remote path.' }
    $expected = (Get-FileHash -LiteralPath $LocalPath -Algorithm SHA256).Hash.ToLowerInvariant()
    $remote = (Invoke-AwsSsh "sha256sum $RemotePath 2>/dev/null || true" | Out-String).Trim()
    if (-not $remote.StartsWith($expected)) {
        if (-not $TransferIfMissing) { throw 'Remote checksum mismatch.' }
        Copy-ToAws -LocalPath $LocalPath -RemotePath $RemotePath
        $remote = (Invoke-AwsSsh "sha256sum $RemotePath" | Out-String).Trim()
        if (-not $remote.StartsWith($expected)) { throw 'Transferred file checksum mismatch.' }
    }
    return $expected
}

function Get-AwsRemoteFreeBytes {
    $output = (Invoke-AwsSsh 'df -B1 --output=avail /opt/signaldesk | tail -n 1' | Out-String).Trim()
    [long]$bytes = 0
    if (-not [long]::TryParse($output, [ref]$bytes)) { throw 'Remote disk availability could not be measured.' }
    return $bytes
}
