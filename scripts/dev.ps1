param(
    [string] $Config,
    [int] $UiPort = 5173
)

$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
if (-not $Config) { $Config = Join-Path $project 'config.yaml' }
$Config = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Config)
$frontend = Join-Path $project 'desktop'
$python = Join-Path $project '.venv/Scripts/python.exe'
$desktop = Join-Path $project '.tools/desktop-target/release/paper-whip-desktop.exe'
$vite = Join-Path $frontend 'node_modules/vite/bin/vite.js'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run scripts/setup.ps1 first.' }
if (-not (Test-Path -LiteralPath $desktop) -or -not (Test-Path -LiteralPath $vite)) {
    & (Join-Path $PSScriptRoot 'build_desktop.ps1')
}
$backendPort = 'from pathlib import Path; import sys; from paper_whip.config import load_settings; print(load_settings(Path(sys.argv[1]), allow_missing=True).web_port)' | & $python - $Config
if ($LASTEXITCODE -ne 0) { throw 'Could not read the Paper Whip backend port.' }
if ($UiPort -eq [int]$backendPort) { throw 'Choose a separate -UiPort for Vite.' }
$backendUrl = "http://127.0.0.1:$backendPort"
$uiUrl = "http://127.0.0.1:$UiPort"
$logs = Join-Path $project '.tools/dev'
New-Item -ItemType Directory -Path $logs -Force | Out-Null

function Wait-LocalApp([string] $Url, [System.Diagnostics.Process] $Process) {
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        if ($Process.HasExited) { break }
        try {
            if ((Invoke-RestMethod -Uri "$Url/api/desktop-health" -TimeoutSec 1).application -eq 'paper-whip') { return }
        } catch { }
        Start-Sleep -Milliseconds 350
    }
    throw "Paper Whip did not respond at $Url. See $logs."
}

$envKeys = @('PAPER_WHIP_DEV_BACKEND', 'PAPER_WHIP_WEB_PORT', 'PAPER_WHIP_SHOW_WORKSPACE', 'PYTHONUTF8')
$oldEnvironment = @{}
foreach ($key in $envKeys) { $oldEnvironment[$key] = [Environment]::GetEnvironmentVariable($key, 'Process') }
$backend = $null
$ui = $null
try {
    $env:PYTHONUTF8 = '1'
    $env:PAPER_WHIP_DEV_BACKEND = $backendUrl
    $env:PAPER_WHIP_WEB_PORT = "$UiPort"
    $env:PAPER_WHIP_SHOW_WORKSPACE = '1'
    $backend = Start-Process -FilePath $python -ArgumentList @('-m', 'paper_whip', '--config', ('"{0}"' -f $Config), 'desktop-backend') -WorkingDirectory $project -PassThru -WindowStyle Hidden -RedirectStandardError (Join-Path $logs 'backend-error.log') -RedirectStandardOutput (Join-Path $logs 'backend.log')
    Wait-LocalApp $backendUrl $backend
    $node = (Get-Command node.exe -ErrorAction Stop).Source
    $ui = Start-Process -FilePath $node -ArgumentList @('"node_modules/vite/bin/vite.js"', '--base', '/', '--strictPort', '--port', "$UiPort") -WorkingDirectory $frontend -PassThru -WindowStyle Hidden -RedirectStandardError (Join-Path $logs 'vite-error.log') -RedirectStandardOutput (Join-Path $logs 'vite.log')
    Wait-LocalApp $uiUrl $ui
    $shell = Start-Process -FilePath $desktop -WorkingDirectory $project -PassThru
    $shell.WaitForExit()
    if ($shell.ExitCode -ne 0) { throw 'Desktop window exited unexpectedly.' }
} finally {
    foreach ($process in @($ui, $backend)) {
        if ($process -and -not $process.HasExited) { Stop-Process -Id $process.Id }
    }
    foreach ($key in $envKeys) { [Environment]::SetEnvironmentVariable($key, $oldEnvironment[$key], 'Process') }
}
