$ErrorActionPreference='Stop'
$opsRoot=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$pythonw=Join-Path $opsRoot '.venv/Scripts/pythonw.exe'
$installed=$false
try {
    $action=New-ScheduledTaskAction -Execute $pythonw -Argument '-m tools.supervise_live' -WorkingDirectory $opsRoot
    $trigger=New-ScheduledTaskTrigger -AtLogOn -User ([Security.Principal.WindowsIdentity]::GetCurrent().Name)
    $principal=New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
    $settings=New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName 'SignalDesk Local Supervisor' -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'Per-user supervision using saved operating intent. No trading.' -Force | Out-Null
    $installed=$true
    Write-Output 'Installed current-user logon task with bounded restart and duplicate prevention.'
} catch { Write-Output "Task Scheduler registration unavailable ($($_.Exception.GetType().Name)); using current-user Windows logon startup." }
if (-not $installed) {
    $runKey='HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
    New-Item -Path $runKey -Force | Out-Null
    $entry=Join-Path $opsRoot 'tools/supervisor_entry.pyw'
    New-ItemProperty -Path $runKey -Name 'SignalDeskSupervisor' -Value ('"'+$pythonw+'" "'+$entry+'"') -PropertyType String -Force | Out-Null
    Write-Output 'Installed HKCU Windows logon startup for SignalDeskSupervisor.'
}
