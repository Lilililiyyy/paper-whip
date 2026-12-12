param(
    [string] $WixArchive
)

$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$version = (Get-Content -LiteralPath (Join-Path $project 'desktop/package.json') -Encoding UTF8 -Raw | ConvertFrom-Json).version
$zip = Join-Path $project "dist/Paper-Whip-$version-windows-x64.zip"
if (-not (Test-Path -LiteralPath "$zip.sha256")) {
    throw 'Run scripts/package_windows.ps1 to build and test the Windows archive first.'
}
if (-not $WixArchive) {
    $WixArchive = Join-Path $project '.tools/wix314-binaries.zip'
    if (-not (Test-Path -LiteralPath $WixArchive)) {
        $url = 'https://github.com/wixtoolset/wix3/releases/download/wix3141rtm/wix314-binaries.zip'
        New-Item -ItemType Directory -Path (Split-Path -Parent $WixArchive) -Force | Out-Null
        Invoke-WebRequest -Uri $url -OutFile $WixArchive -UseBasicParsing
    }
}
$python = Join-Path $project '.tools/package-venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { $python = (Get-Command python.exe -ErrorAction Stop).Source }
& $python -I -B -X utf8 (Join-Path $PSScriptRoot 'msi/build.py') $zip $WixArchive
if ($LASTEXITCODE -ne 0) { throw 'MSI build or verification failed.' }
