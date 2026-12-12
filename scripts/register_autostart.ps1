param(
    [string] $Config,
    [string] $TaskName = 'PaperWhip',
    [switch] $Remove,
    [switch] $Status,
    [switch] $Packaged,
    [switch] $Json
)

$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$launcher = Join-Path $PSScriptRoot 'start_tray.vbs'
if (-not $Config) { $Config = Join-Path $project 'config.yaml' }
$Config = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Config)
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$user = $identity.Name
if ($Packaged) {
    $program = Join-Path $project 'PaperWhip.exe'
    $arguments = '--autostart'
} else {
    $program = Join-Path $env:SystemRoot 'System32/wscript.exe'
    $arguments = '//B //Nologo "{0}" "{1}"' -f $launcher, $Config
}

$taskError = $null
$task = Get-ScheduledTask -TaskName $TaskName -TaskPath '\' -ErrorAction SilentlyContinue -ErrorVariable taskError |
    Where-Object TaskName -eq $TaskName
foreach ($taskFailure in $taskError) {
    if ($taskFailure.FullyQualifiedErrorId -ne 'CmdletizationQuery_NotFound,Get-ScheduledTask') {
        throw $taskFailure
    }
}
$ownsTask = $task -and @($task.Actions).Count -eq 1 -and
    $task.Actions[0].Execute -eq $program -and $task.Actions[0].Arguments -eq $arguments -and
    $task.Principal.UserId -in @($user, $identity.User.Value, $env:USERNAME)
$logonTrigger = $task.Triggers | Where-Object { $_.Enabled -and $_.CimClass.CimClassName -eq 'MSFT_TaskLogonTrigger' }
$enabled = [bool]($ownsTask -and $task.Settings.Enabled -and $logonTrigger)

if (-not $Status) {
    if ($task -and -not $ownsTask -and ($Json -or -not $Remove)) {
        Write-Warning 'The task name is already in use by another launcher or configuration.'
        exit 3
    }
    if ($Remove) {
        if ($task) { Unregister-ScheduledTask -TaskName $TaskName -TaskPath '\' -Confirm:$false }
        $enabled = $false
    } elseif (-not $enabled) {
        if ($Packaged -and -not (Test-Path -LiteralPath $program)) {
            throw 'PaperWhip.exe is missing. Extract the complete archive.'
        }
        if (-not $Packaged -and -not (Test-Path -LiteralPath (Join-Path $project '.venv/Scripts/pythonw.exe'))) {
            throw 'Run scripts/setup.ps1 before registering autostart.'
        }
        $action = New-ScheduledTaskAction -Execute $program -Argument $arguments -WorkingDirectory $project
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
        $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
        Register-ScheduledTask -TaskName $TaskName -TaskPath '\' -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
        $enabled = $true
    }
}
if ($Status -or $Json) {
    @{enabled = $enabled} | ConvertTo-Json -Compress
} elseif ($enabled) {
    Write-Host "$TaskName will start at the next sign-in for $user."
}
