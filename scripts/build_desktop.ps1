param(
    [switch] $InstallRust,
    [switch] $NativeOnly,
    [switch] $Test,
    [string] $TargetDir
)

$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$rust = Join-Path $project '.tools/rust'
$rustBin = Join-Path $rust 'cargo/bin'
$portableCargo = Join-Path $rustBin 'cargo.exe'
$native = Join-Path $project 'desktop/src-tauri/Cargo.toml'
$target = if ($TargetDir) { $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($TargetDir) } else { Join-Path $project '.tools/desktop-target' }
$savedEnvironment = @{}
foreach ($key in @('CARGO_HOME', 'RUSTUP_HOME', 'PATH', 'CARGO_ENCODED_RUSTFLAGS')) {
    $savedEnvironment[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
}

try {
    $cargo = Get-Command cargo.exe -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $portableCargo) {
        $cargo = $portableCargo
    } elseif ($cargo) {
        $cargo = $cargo.Source
    } elseif ($InstallRust) {
        New-Item -ItemType Directory -Path $rust -Force | Out-Null
        $installer = Join-Path $rust 'rustup-init.exe'
        $uri = 'https://static.rust-lang.org/rustup/dist/x86_64-pc-windows-msvc/rustup-init.exe'
        Invoke-WebRequest -Uri $uri -UseBasicParsing -OutFile $installer
        $checksum = (Invoke-WebRequest -Uri "$uri.sha256" -UseBasicParsing).Content
        if ($checksum -is [byte[]]) { $checksum = [Text.Encoding]::ASCII.GetString($checksum) }
        $expected = [regex]::Match($checksum, '^[a-fA-F0-9]{64}').Value
        if (-not $expected -or (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash -ne $expected) {
            throw 'Rustup installer checksum failed.'
        }
        $env:CARGO_HOME = Join-Path $rust 'cargo'
        $env:RUSTUP_HOME = Join-Path $rust 'rustup'
        & $installer -y --no-modify-path --default-host x86_64-pc-windows-msvc --default-toolchain stable --profile minimal
        if ($LASTEXITCODE -ne 0) { throw 'Rustup installation failed.' }
        $cargo = $portableCargo
    } else {
        throw 'Rust was not found. Run scripts/build_desktop.ps1 -InstallRust to install a workspace-local toolchain.'
    }

    if ($cargo -eq $portableCargo) {
        $env:CARGO_HOME = Join-Path $rust 'cargo'
        $env:RUSTUP_HOME = Join-Path $rust 'rustup'
        $env:Path = "$rustBin;$env:Path"
    }

    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio/Installer/vswhere.exe'
    $msvc = Get-Command cl.exe -ErrorAction SilentlyContinue
    if (-not $msvc -and (Test-Path -LiteralPath $vswhere)) {
        $msvc = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    }
    if (-not $msvc) {
        throw 'Install Visual Studio Build Tools with Desktop development with C++ and a Windows SDK. See https://v2.tauri.app/start/prerequisites/'
    }

    if (-not $NativeOnly) {
        $pnpm = Get-Command pnpm.cmd -ErrorAction Stop
        $frontend = Join-Path $project 'desktop'
        & $pnpm.Source --dir $frontend install --frozen-lockfile
        if ($LASTEXITCODE -ne 0) { throw 'Desktop frontend dependency install failed.' }
        & $pnpm.Source --dir $frontend run build
        if ($LASTEXITCODE -ne 0) { throw 'Desktop frontend build failed.' }
    }

    # Keep absolute build paths out of panic messages embedded in the distributed binary.
    $flags = @()
    if ($env:CARGO_ENCODED_RUSTFLAGS) {
        $flags += $env:CARGO_ENCODED_RUSTFLAGS
    } elseif ($env:RUSTFLAGS) {
        $flags += $env:RUSTFLAGS -split '\s+'
    }
    $flags += "--remap-path-prefix=$HOME=/build/user"
    $flags += "--remap-path-prefix=$project=/build/paper-whip"
    $flags += "--remap-path-prefix=$target=/build/target"
    $env:CARGO_ENCODED_RUSTFLAGS = $flags -join [char]31
    & $cargo build --manifest-path $native --release --target-dir $target --locked
    if ($LASTEXITCODE -ne 0) { throw 'Native desktop build failed.' }
    if ($Test) {
        & $cargo test --manifest-path $native --release --target-dir $target --locked
        if ($LASTEXITCODE -ne 0) { throw 'Native desktop tests failed.' }
    }
    Write-Output "Desktop application: $(Join-Path $target 'release/paper-whip-desktop.exe')"
} finally {
    foreach ($key in $savedEnvironment.Keys) {
        [Environment]::SetEnvironmentVariable($key, $savedEnvironment[$key], 'Process')
    }
}
