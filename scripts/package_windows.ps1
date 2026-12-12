param(
    [string] $NativeExe,
    [switch] $SkipSetup
)

$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$previousEnv = $env:UV_PROJECT_ENVIRONMENT
if ($NativeExe) { $NativeExe = (Resolve-Path -LiteralPath $NativeExe).Path }
Push-Location -LiteralPath $project
try {
    if (-not $NativeExe) {
        & ./scripts/build_desktop.ps1 -InstallRust
        $NativeExe = '.tools/desktop-target/release/paper-whip-desktop.exe'
    }
    $env:UV_PROJECT_ENVIRONMENT = Join-Path $project '.tools/package-venv'
    $python = Join-Path $env:UV_PROJECT_ENVIRONMENT 'Scripts/python.exe'
    if (-not $SkipSetup) {
        uv sync --locked --no-dev --inexact
        if ($LASTEXITCODE -ne 0) { throw 'Backend dependency install failed.' }
        uv pip install --python $python 'pyinstaller==6.19.0'
        if ($LASTEXITCODE -ne 0) { throw 'PyInstaller install failed.' }
    }
    & $python -B -X utf8 scripts/package_windows.py --native-exe $NativeExe
    if ($LASTEXITCODE -ne 0) { throw 'Bundle build or smoke test failed.' }
} finally {
    $env:UV_PROJECT_ENVIRONMENT = $previousEnv
    Pop-Location
}
