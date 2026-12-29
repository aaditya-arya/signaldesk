param([ValidateRange(1,1000)][int]$Lines = 100)
. (Join-Path $PSScriptRoot 'Aws-Common.ps1')
$output = Invoke-AwsSsh "sudo -n journalctl -u signaldesk.service -n $Lines --no-pager --output=short-iso"
foreach ($line in $output) {
    $safe = [string]$line
    if ($safe -match '(?i)authorization|api[_-]?key|token|secret|password|totp|credential|cookie|\bpin\b') {
        '[redacted sensitive log line]'
        continue
    }
    $safe = [regex]::Replace($safe, 'AIza[0-9A-Za-z_-]{20,}|gsk_[0-9A-Za-z]{20,}|gh[pousr]_[0-9A-Za-z]{20,}', '[REDACTED]')
    $safe
}
