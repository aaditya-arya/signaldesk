param()
. (Join-Path $PSScriptRoot 'Aws-Common.ps1')

$report = (Invoke-AwsSsh 'sudo -n -u signaldesk cat /opt/signaldesk/runtime/validation-2026-12-28/CONSOLIDATED.json' | Out-String).Trim()
if (-not $report) { throw 'Monday validation report is not available yet.' }
$parsed = $report | ConvertFrom-Json
if ($parsed.date_ist -ne '2026-12-28') { throw 'Unexpected validation report date.' }
$report
