<#
.SYNOPSIS
Registers AIVOLVE Guardian AI standalone background service as a Windows Scheduled Task.
Requires explicit operator execution. Does not modify trading engine state.
#>
param(
    [int]$IntervalSeconds = 180
)

$TaskName = "AIVOLVE_Guardian_AI_Service"
$PythonExe = "D:\ReactJs\aivolve-trading-ai\backend\.venv\Scripts\python.exe"
$WorkDir = "D:\ReactJs\aivolve-trading-ai\backend"
$Args = "-m app.guardian.service --interval $IntervalSeconds"

$Action = New-ScheduledTaskAction -Execute $PythonExe -Argument $Args -WorkingDirectory $WorkDir
$Trigger = New-ScheduledTaskTrigger -AtLogOn
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Description "AIVOLVE v3.0 Local Autonomous Guardian AI Supervisory Service" -Force
Write-Host "Registered Windows Scheduled Task: $TaskName (Interval=${IntervalSeconds}s)"
