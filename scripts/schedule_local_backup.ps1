param(
    [string]$At = '02:15',
    [string]$TaskName = 'Toji nightly database backup'
)
$ErrorActionPreference = 'Stop'
$projectDirectory = Split-Path -Parent $PSScriptRoot
$pythonExecutable = (Get-Command python -CommandType Application | Select-Object -First 1).Source
$backupScript = Join-Path $PSScriptRoot 'run_local_backup.py'
if (-not (Test-Path -LiteralPath $backupScript -PathType Leaf)) { throw 'Local backup script is missing' }
# Do not replace an unrelated or previously configured task implicitly.
if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    throw 'A task with this name already exists. Inspect it in Task Scheduler before changing it.'
}
# Verify one real encrypted backup succeeds before enabling the schedule.
& $pythonExecutable $backupScript
if ($LASTEXITCODE -ne 0) { throw 'Backup verification failed; no task was registered' }
$action = New-ScheduledTaskAction -Execute $pythonExecutable -Argument ('"' + $backupScript + '"') -WorkingDirectory $projectDirectory
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Encrypted local PostgreSQL backup; requires Docker and a signed-in Windows session' | Out-Null
Write-Output ('Registered daily backup at ' + $At + ' local time. Keep Docker available; missed runs start when the signed-in session becomes available.')
