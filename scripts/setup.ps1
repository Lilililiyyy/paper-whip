param(
    [string] $PaperFile,
    [string] $PaperDir,
    [string] $Config,
    [int] $TargetWords,
    [string] $Deadline,
    [switch] $OpenActivityWatchDownload,
    [switch] $BuildDesktop
)

$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
if (-not $Config) { $Config = Join-Path $project 'config.yaml' }
$Config = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Config)
if ($PaperFile -and $PaperDir) { throw 'Pass either -PaperFile or -PaperDir.' }
if ($PaperFile) { $PaperFile = (Resolve-Path -LiteralPath $PaperFile).Path }
if ($PaperDir) { $PaperDir = (Resolve-Path -LiteralPath $PaperDir).Path }

foreach ($tool in @('uv', 'git', 'pandoc')) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "$tool was not found on PATH. See README.md for installation links."
    }
}

Push-Location -LiteralPath $project
try {
    uv sync --locked --no-dev
    if ($LASTEXITCODE -ne 0) { throw 'uv sync failed' }
    if (($PaperFile -or $PaperDir) -and -not (Test-Path -LiteralPath $Config)) {
        $initArgs = @('--config', $Config, 'init')
        if ($PaperFile) { $initArgs += @('--paper-file', $PaperFile) } else { $initArgs += @('--paper-dir', $PaperDir) }
        if ($TargetWords) { $initArgs += @('--target-words', "$TargetWords") }
        if ($Deadline) { $initArgs += @('--deadline', $Deadline) }
        uv run --no-sync paper-whip @initArgs
        if ($LASTEXITCODE -ne 0) { throw 'paper-whip init failed' }
    }
    uv run --no-sync paper-whip --config $Config check-aw
    if ($LASTEXITCODE -ne 0) {
        $portable = Join-Path $project '.tools/activitywatch/aw-qt.exe'
        if (Test-Path -LiteralPath $portable) { Write-Host "ActivityWatch portable is available at $portable" }
        Write-Host 'ActivityWatch download: https://activitywatch.net/downloads/'
        Write-Host 'Start ActivityWatch to enable the window and AFK timers.'
    }
    if (-not (Test-Path -LiteralPath $Config)) {
        Write-Host 'Select your DOCX in the desktop settings, or pass -PaperFile "D:\thesis.docx".'
    }
    if ($BuildDesktop) { & (Join-Path $PSScriptRoot 'build_desktop.ps1') }
    if ($OpenActivityWatchDownload) { Start-Process 'https://activitywatch.net/downloads/' }
} finally {
    Pop-Location
}
