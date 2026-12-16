param([switch]$PreserveIntent)
$ErrorActionPreference = 'Stop'
$liveRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$liveIds = @()
foreach ($liveRecordName in @('live-launch.json','live-process.json')) {
    $liveRecordPath = Join-Path $liveRoot "runtime/$liveRecordName"
    if (-not (Test-Path -LiteralPath $liveRecordPath)) { continue }
    try {
        $liveRecord = Get-Content -LiteralPath $liveRecordPath -Raw | ConvertFrom-Json
        if ($liveRecord.root -and $liveRecord.root -ne $liveRoot) {
            Write-Warning "Ignoring $liveRecordName from another workspace."
            continue
        }
        $liveIds += @($liveRecord.backend_pid, $liveRecord.frontend_pid, $liveRecord.backend_launcher_pid)
    } catch { Write-Warning "Could not read $liveRecordName; checking workspace process commands instead." }
}

function Test-SignalDeskProcess($Process) {
    $liveCommand = ($Process.CommandLine -replace '/','\')
    return ($liveCommand -match [regex]::Escape($liveRoot + '\') -and
        $liveCommand -match 'tools\.(?:run_live|run_engine|refresh_live_learning|supervise_live)(?:\s|$)|uvicorn\s+server\.app:app|vite[\\/]bin[\\/]vite\.js')
}

# Recover workspace processes even if startup was interrupted before PID records were written.
$liveTasks = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe' OR Name='node.exe'" | Where-Object { Test-SignalDeskProcess $_ })
$liveIds += @($liveTasks | ForEach-Object { $_.ProcessId })
if (-not $PreserveIntent) {
    Push-Location $liveRoot
    try {
        & (Join-Path $liveRoot '.venv/Scripts/python.exe') -m tools.live_control --offline --intent STOPPED --origin windows_stop_button
        if ($LASTEXITCODE -ne 0) { throw 'Could not save STOPPED intent. Processes have not been terminated; inspect the database write error.' }
    } catch { throw "Stop intent could not be persisted; no process was terminated. $_" }
    finally { Pop-Location }
}
foreach ($liveId in ($liveIds | Where-Object { $_ } | Select-Object -Unique)) {
    $liveTask = Get-CimInstance Win32_Process -Filter "ProcessId=$liveId" -ErrorAction SilentlyContinue
    if (-not $liveTask) { continue }
    if (-not $liveTask.CommandLine) {
        Wait-Process -Id $liveId -Timeout 2 -ErrorAction SilentlyContinue
        if (-not (Get-Process -Id $liveId -ErrorAction SilentlyContinue)) { continue }
    }
    if (-not (Test-SignalDeskProcess $liveTask)) {
        Write-Warning "Refusing to stop PID $liveId because its command does not match this workspace."
        continue
    }
    try {
        Stop-Process -Id $liveId -ErrorAction Stop
        Wait-Process -Id $liveId -Timeout 10 -ErrorAction SilentlyContinue
    } catch {
        if (Get-Process -Id $liveId -ErrorAction SilentlyContinue) {
            Write-Warning "Could not terminate SignalDesk PID ${liveId}: $($_.Exception.Message)"
        }
    }
}
# Windows termination and CIM inventory updates are asynchronous. Poll actual
# process liveness before reporting failure; do not label a race as permissions.
$liveDeadline = (Get-Date).AddSeconds(10)
do {
    $liveRemaining = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe' OR Name='node.exe'" | Where-Object { (Test-SignalDeskProcess $_) -and (Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue) })
    if (-not $liveRemaining.Count) { break }
    foreach ($liveTask in $liveRemaining) { Stop-Process -Id $liveTask.ProcessId -ErrorAction SilentlyContinue }
    Start-Sleep -Milliseconds 250
} while ((Get-Date) -lt $liveDeadline)
$liveRemaining = @($liveRemaining | Where-Object { Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue })
if ($liveRemaining.Count) {
    $liveDetails = ($liveRemaining | ForEach-Object { "PID $($_.ProcessId) ($($_.Name))" }) -join ', '
    throw "SignalDesk has not exited after waiting: $liveDetails. See any specific termination errors above."
}
Write-Output 'SignalDesk is stopped. No collectors, research workers or Telegram delivery remain running. Databases, queues and delivery receipts are retained.'
