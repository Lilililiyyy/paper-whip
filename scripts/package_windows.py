"""Build a fresh, allowlisted Windows archive and exercise the packaged backend."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
from importlib import metadata
import io
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

import windows_vendor


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "dist"


def freeze(stage: Path) -> Path:
    if sys.platform != "win32" or platform.machine().lower() != "amd64" or sys.maxsize < 2**32:
        raise RuntimeError("Build on Windows x64 with 64-bit Python.")
    work = stage / "build"
    command = [
        sys.executable, "-B", "-m", "PyInstaller", "--onedir", "--windowed", "--noupx",
        "--name", "PaperWhip", "--icon", ROOT / "desktop/src-tauri/icons/icon.ico",
        "--paths", ROOT / "src", "--distpath", stage, "--workpath", work, "--specpath", work,
        "--collect-data", "docx", "--collect-data", "tzdata", "--collect-submodules", "uvicorn",
        "--hidden-import", "anyio._backends._asyncio", ROOT / "scripts/windows_launcher.py",
    ]
    env = {**os.environ, "PYINSTALLER_CONFIG_DIR": str(work), "PYTHONDONTWRITEBYTECODE": "1"}
    subprocess.run(command, cwd=ROOT, check=True, env=env)
    return stage / "PaperWhip"


def copy_file(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def copy_frontend_licenses(bundle: Path) -> None:
    modules = (ROOT / "desktop/node_modules").resolve()
    react_dom = (modules / "react-dom").resolve()
    # pnpm links scheduler next to the resolved react-dom package.
    candidates = (react_dom / "node_modules/scheduler", react_dom.parent / "scheduler", modules / "scheduler")
    scheduler = next((path for path in candidates if (path / "package.json").is_file()), modules / "scheduler")
    packages = {"react": modules / "react", "react-dom": react_dom, "scheduler": scheduler}
    for name, folder in packages.items():
        manifest = (folder / "package.json").resolve()
        license_file = (folder / "LICENSE").resolve()
        if not all(path.is_relative_to(modules) and path.is_file() for path in (manifest, license_file)):
            raise RuntimeError(f"Missing local {name} license. Reinstall the locked desktop dependencies.")
        package = json.loads(manifest.read_text(encoding="utf-8"))
        if package["name"] != name or package["license"] != "MIT":
            raise RuntimeError(f"Review the license for {name} before packaging.")
        copy_file(license_file, bundle / "licenses/frontend" / f"{name}-LICENSE.txt")


def copy_rust_licenses(bundle: Path) -> None:
    # Use only cached archives whose checksums match Cargo.lock. A Windows
    # build usually has no local copy of crates specific to other platforms.
    cargo = ROOT / ".tools/rust/cargo"
    if not cargo.is_dir():
        cargo = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo"))
    cache = {file.name: file for file in (cargo / "registry/cache").glob("index.crates.io-*/*.crate")}
    lock = (ROOT / "desktop/src-tauri/Cargo.lock").read_text(encoding="utf-8")
    records = re.findall(
        r'\[\[package\]\]\nname = "([^"]+)"\nversion = "([^"]+)"\n'
        r'source = "registry\+https://github.com/rust-lang/crates.io-index"\nchecksum = "([0-9a-f]{64})"', lock,
    )

    def notices(record):
        name, version, checksum = record
        label = f"{name}-{version}"
        path = cache.get(f"{label}.crate")
        if not path:
            return []
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != checksum:
            raise RuntimeError(f"Cargo archive checksum mismatch for {label}.")
        files = []
        pattern = re.compile(re.escape(label) + r"/(?:LICEN[CS]E|NOTICE|COPYING|COPYRIGHT)[a-z0-9._-]*", re.I)
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
            for entry in archive:
                if entry.isfile() and pattern.fullmatch(entry.name):
                    files.append((entry.name, archive.extractfile(entry).read().decode("utf-8", errors="replace")))
            if not files:
                manifest = archive.extractfile(f"{label}/Cargo.toml").read().decode("utf-8")
                if match := re.search(r'^license = "([^"]+)"', manifest, re.M):
                    files.append((f"{label}/Cargo.toml", f"license = {match[1]}"))
        return files

    # Identical upstream texts share one section, with all sources listed.
    groups = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for files in pool.map(notices, records):
            for name, text in files:
                groups.setdefault(text, []).append(name)
    if groups:
        sections = ["\n".join(names) + "\n\n" + text for text, names in groups.items()]
        (bundle / "licenses/Rust.txt").write_text("\n\n--------------------\n\n".join(sections), encoding="utf-8")


def copy_notices(bundle: Path) -> None:
    copy_frontend_licenses(bundle)
    copy_rust_licenses(bundle)
    for filename in ("LICENSE", "PRIVACY.md", "desktop/src-tauri/THIRD_PARTY.md", "desktop/src-tauri/LICENSE"):
        copy_file(ROOT / filename, bundle / filename)
    notices = (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8")
    notices = notices.replace("](desktop/public/licenses/", "](desktop/dist/licenses/")
    notices = notices.replace("](src/paper_whip/static/", "](_internal/paper_whip/static/")
    (bundle / "THIRD_PARTY.md").write_text(notices, encoding="utf-8")
    for item in metadata.distributions():
        if item.name == "paper-whip":
            continue
        for file in item.files or []:
            if not file.parts[0].endswith(".dist-info") or ".." in file.parts:
                continue
            if file.name.lower().startswith(("license", "notice", "copying", "copyright")):
                copy_file(Path(item.locate_file(file)), bundle / "licenses" / file)
    copy_file(Path(sys.base_prefix) / "LICENSE.txt", bundle / "licenses/Python-LICENSE.txt")


def assemble(bundle: Path, native_exe: Path) -> None:
    copy_file(native_exe, bundle / "desktop/paper-whip-desktop.exe")
    frontend = Path("desktop/dist")
    index = (ROOT / frontend / "index.html").read_text(encoding="utf-8")
    assets = re.findall(r'"/desktop/(assets/[a-zA-Z0-9._-]+\.(?:css|js))"', index)
    if not any(name.endswith(".js") for name in assets):
        raise RuntimeError("Rebuild the desktop UI before packaging.")
    for filename in ("index.html", "paper-whip.svg", "licenses/FEATHER.md", "licenses/LUCIDE.md", *assets):
        copy_file(ROOT / frontend / filename, bundle / frontend / filename)
    for filename in ("index.html", "dashboard.css", "dashboard.js", "chart.umd.min.js",
                     "Chart.js-LICENSE.md", "kurkle-color-LICENSE.md"):
        copy_file(ROOT / "src/paper_whip/static" / filename, bundle / "_internal/paper_whip/static" / filename)
    copy_file(ROOT / "scripts/register_autostart.ps1", bundle / "scripts/register_autostart.ps1")
    for filename in ("docs/onboarding.md", "docs/tracking.md", "docs/features.md",
                     "docs/sample.md", "docs/example/paper-whip-demo.docx"):
        copy_file(ROOT / filename, bundle / filename)
    guide = (ROOT / "docs/windows.md").read_text(encoding="utf-8")
    (bundle / "Windows.txt").write_text(guide, encoding="utf-8", newline="\r\n")
    copy_notices(bundle)
    windows_vendor.install(bundle)


def verify(bundle: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="paper-whip-test-") as folder:
        env = {**os.environ, "PATH": str(Path(os.environ["SystemRoot"]) / "System32")}
        run = subprocess.run([bundle / "PaperWhip.exe", "--self-test"], cwd=folder, env=env, timeout=120)
        if run.returncode:
            log = Path(folder) / "self-test-error.log"
            raise RuntimeError(log.read_text(encoding="utf-8") if log.exists() else f"Exit code {run.returncode}")


def archive(bundle: Path) -> None:
    version = json.loads((ROOT / "desktop/package.json").read_text(encoding="utf-8"))["version"]
    OUTPUT.mkdir(exist_ok=True)
    target = OUTPUT / f"Paper-Whip-{version}-windows-x64.zip"
    # Compress and check the complete bundle locally, even when dist/ is a network drive.
    staged = bundle.parent / target.name
    with zipfile.ZipFile(staged, "w", zipfile.ZIP_DEFLATED) as package:
        for file in sorted(bundle.rglob("*")):
            if file.is_file():
                package.write(file, Path("Paper-Whip") / file.relative_to(bundle))
    with zipfile.ZipFile(staged) as package:
        corrupt = package.testzip()
        if corrupt:
            raise RuntimeError(f"Corrupt archive member: {corrupt}")
    digest = windows_vendor.sha256(staged)
    pending = target.with_suffix(".zip.tmp")
    shutil.copyfile(staged, pending)
    windows_vendor.check_digest(pending, digest)
    pending.replace(target)
    target.with_suffix(".zip.sha256").write_text(f"{digest}  {target.name}\n", encoding="ascii")
    print(f"Smoke test passed. {target}\nSHA256 {digest}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--native-exe", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="paper-whip-build-") as directory:
        package_root = freeze(Path(directory))
        assemble(package_root, args.native_exe)
        verify(package_root)
        archive(package_root)
