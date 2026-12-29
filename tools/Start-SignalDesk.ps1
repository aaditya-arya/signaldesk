param([switch]$CheckOnly, [switch]$OpenDashboard, [switch]$Development, [switch]$HoldDelivery, [switch]$PreserveControls)
$ErrorActionPreference = 'Stop'
$liveRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$livePython = Join-Path $liveRoot '.venv/Scripts/python.exe'
$liveVite = Join-Path $liveRoot 'node_modules/vite/bin/vite.js'
$liveDependencies = @($livePython, (Join-Path $liveRoot 'dist/index.html'))
if ($Development) { $liveDependencies += $liveVite }
foreach ($liveDependency in $liveDependencies) {
    if (-not (Test-Path -LiteralPath $liveDependency)) {
        throw "Missing $liveDependency. Complete dependency installation and npm run build in README.md first."
    }
}
$livePorts = @(3000)
if ($Development) { $liveNode = (Get-Command node.exe -ErrorAction Stop).Source; $livePorts += 5173 }
if (Get-NetTCPConnection -LocalPort $livePorts -State Listen -ErrorAction SilentlyContinue) {
    $existing=$null
    try { $existing=Invoke-RestMethod 'http://127.0.0.1:3000/api/system/status' -TimeoutSec 3 } catch { }
    if ($existing -and $existing.running -and $existing.live_paper) {
        $owner=Get-CimInstance Win32_Process -Filter "ProcessId=$($existing.pid)"
        if ($owner.CommandLine -match [regex]::Escape($liveRoot) -and $owner.CommandLine -match 'tools\.run_live') {
            if ($HoldDelivery -and -not $existing.version.external_delivery_hold) { throw 'Delivery is not held on this existing process. Use an authorized restart with HoldDelivery.' }
            if (-not $CheckOnly) {
                Push-Location $liveRoot
                try {
                    if (-not $PreserveControls) { & $livePython -m tools.live_control --offline --intent RUNNING --origin windows_start_button }
                    Start-Process -FilePath (Join-Path $liveRoot '.venv/Scripts/pythonw.exe') -ArgumentList @('-m','tools.supervise_live') -WorkingDirectory $liveRoot -WindowStyle Hidden | Out-Null
                } finally { Pop-Location }
                if ($OpenDashboard) { Start-Process 'http://127.0.0.1:3000/#news' }
            }
            Write-Output 'SignalDesk is already running. No duplicate backend or workers were launched.'
            return
        }
    }
    throw 'A required SignalDesk port is already in use. Use Stop SignalDesk.cmd first; unrelated services will not be stopped.'
}
if ($CheckOnly) {
    Write-Output 'Startup prerequisites passed. No server, worker, browser or delivery was started.'
    return
}
if (-not $PreserveControls) {
    Push-Location $liveRoot
    try {
        & $livePython -m tools.live_control --offline --intent RUNNING --origin windows_start_button
        if ($LASTEXITCODE -ne 0) { throw 'Could not save RUNNING operating intent.' }
    } finally { Pop-Location }
}

function Wait-SignalDeskUrl([string]$Url, $Process) {
    for ($liveAttempt = 0; $liveAttempt -lt 60; $liveAttempt++) {
        $Process.Refresh()
        if ($Process.HasExited) { throw 'A SignalDesk process exited during startup. Check runtime/logs.' }
        try {
            $liveResponse = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 1
            if ($liveResponse.StatusCode -eq 200) { return }
        } catch { }
        Start-Sleep -Milliseconds 500
    }
    throw "Timed out waiting for $Url. Check runtime/logs."
}

New-Item -ItemType Directory -Force (Join-Path $liveRoot 'runtime/logs') | Out-Null
$liveLaunchPath = Join-Path $liveRoot 'runtime/live-launch.json'
$liveLaunch = @{root=$liveRoot; started_at=(Get-Date).ToUniversalTime().ToString('o')}
try {
    $liveArguments = @('-m','tools.run_live','--port','3000')
    if ($HoldDelivery) { $liveArguments += '--hold-delivery' }
    $liveBackend = Start-Process -FilePath $livePython -ArgumentList $liveArguments -WorkingDirectory $liveRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $liveRoot 'runtime/logs/live-backend.out.log') -RedirectStandardError (Join-Path $liveRoot 'runtime/logs/live-backend.err.log') -PassThru
    $liveLaunch.backend_launcher_pid = $liveBackend.Id
    $liveLaunch | ConvertTo-Json | Set-Content -LiteralPath $liveLaunchPath
    Wait-SignalDeskUrl 'http://127.0.0.1:3000/api/system/status' $liveBackend
    if ($Development) {
        $liveFrontend = Start-Process -FilePath $liveNode -ArgumentList @(('"'+$liveVite+'"'),'--host','127.0.0.1','--port','5173','--strictPort') -WorkingDirectory $liveRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $liveRoot 'runtime/logs/live-frontend.out.log') -RedirectStandardError (Join-Path $liveRoot 'runtime/logs/live-frontend.err.log') -PassThru
        $liveLaunch.frontend_pid = $liveFrontend.Id
        $liveLaunch | ConvertTo-Json | Set-Content -LiteralPath $liveLaunchPath
        Wait-SignalDeskUrl 'http://127.0.0.1:5173/' $liveFrontend
    }
    Start-Process -FilePath (Join-Path $liveRoot '.venv/Scripts/pythonw.exe') -ArgumentList @('-m','tools.supervise_live') -WorkingDirectory $liveRoot -WindowStyle Hidden | Out-Null
    Write-Output 'SignalDesk is running: http://127.0.0.1:3000/#commodities'
    Write-Output 'Saved worker/alert preferences are retained when PreserveControls is selected. Predictions and trading remain disabled.'
    if ($HoldDelivery) { Write-Output 'External Telegram delivery is held for this process until separately authorized.' }
    Write-Output 'Use Stop SignalDesk.cmd to stop the whole system. Closing this window does not stop it.'
    if ($OpenDashboard) { Start-Process 'http://127.0.0.1:3000/#commodities' }
} catch {
    $liveStartupError = $_
    # A failed startup is not a user-requested Stop. Retain RUNNING intent and
    # let bounded supervision recover; never persist pause-all during cleanup.
    Start-Process -FilePath (Join-Path $liveRoot '.venv/Scripts/pythonw.exe') -ArgumentList @('-m','tools.supervise_live') -WorkingDirectory $liveRoot -WindowStyle Hidden | Out-Null
    throw $liveStartupError
}
