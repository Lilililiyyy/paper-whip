"""Fetch versioned, checksum-pinned upstream packages at build time only."""

import hashlib
from pathlib import Path, PurePosixPath, PureWindowsPath
import shutil
import stat
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen
from zipfile import ZipFile


CACHE = Path(__file__).resolve().parents[1] / ".tools/vendor"
# Archive SHA-256 values come from the respective GitHub release assets.
# Retain the upstream notices inside each ZIP as well as the project licenses.
PACKAGES = {
    "git": (
        "https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-2.56.1.2-64-bit.zip",
        "e9a9cad9be796c049d2bf709aadb728d85615011675b8e0c67548bda66f30d28",
        "cmd/git.exe",
    ),
    "pandoc": (
        "https://github.com/jgm/pandoc/releases/download/3.14/pandoc-3.14-windows-x86_64.zip",
        "0144b96e8c7b023fd382ec5ef5bdc475e873f1019d6fa72502492df2c9a94a3b",
        "pandoc.exe",
    ),
    "activitywatch": (
        "https://github.com/ActivityWatch/activitywatch/releases/download/v0.14.3/activitywatch-v0.14.3-windows-x86_64.zip",
        "f86fb8b226103d412d64c71a781817775180e71cd27a79481a0e4653d2da18c3",
        "aw-qt.exe",
    ),
}
LICENSES = {
    "git-COPYING.txt": (
        "https://raw.githubusercontent.com/git-for-windows/git/v2.56.1.windows.2/COPYING",
        "5b2198d1645f767585e8a88ac0499b04472164c0d2da22e75ecf97ef443ab32e",
    ),
    "pandoc-COPYING.md": (
        "https://raw.githubusercontent.com/jgm/pandoc/3.14/COPYING.md",
        "3ebfbf9235b049d384cdba5a66a1a3434bb544391e720b76faa8e1b3ee61a4e5",
    ),
    "activitywatch-LICENSE.txt": (
        "https://raw.githubusercontent.com/ActivityWatch/activitywatch/v0.14.3/LICENSE.txt",
        "3f3d9e0024b1921b067d6f7f88deb4a60cbe7a78e76c64e3f1d7fc3b779b9d04",
    ),
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def check_digest(path: Path, checksum: str) -> None:
    if sha256(path) != checksum:
        raise ValueError(f"Unexpected SHA-256 for {path}. Check the official release before replacing this file.")


def fetch(path: Path, url: str, checksum: str) -> None:
    if path.exists():
        check_digest(path, checksum)
        return
    print(f"Downloading {url}", flush=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as folder:
        pending = Path(folder) / path.name
        request = Request(url, headers={"User-Agent": "PaperWhip-Windows-Build"})
        with urlopen(request, timeout=120) as source, pending.open("xb") as target:
            shutil.copyfileobj(source, target)
        check_digest(pending, checksum)
        pending.replace(path)


def extract(archive: Path, target: Path, executable: str) -> None:
    """Strip only an upstream wrapper directory. Never copy an installed tool or a working tree."""
    with ZipFile(archive) as package:
        files = []
        for item in package.infolist():
            name = item.filename.replace("\\", "/")
            path = PurePosixPath(name)
            if (not path.parts or path.is_absolute() or ":" in name or ".." in path.parts
                    or any(part.endswith((" ", ".")) for part in path.parts)
                    or PureWindowsPath(name).is_reserved() or stat.S_ISLNK(item.external_attr >> 16)):
                raise ValueError(f"Unsafe path in {archive.name}: {name}")
            if not item.is_dir():
                files.append((item, path))
        depth = len(PurePosixPath(executable).parts)
        roots = [p.parents[depth - 1] for _, p in files if p.match(executable)]
        if len(roots) != 1:
            raise ValueError(f"Expected one {executable} in {archive.name}")
        for item, path in files:
            output = target / path.relative_to(roots[0])
            output.parent.mkdir(parents=True, exist_ok=True)
            with package.open(item) as source, output.open("xb") as destination:
                shutil.copyfileobj(source, destination)


def install(bundle: Path, cache: Path = CACHE) -> None:
    notices = bundle / "licenses/vendor"
    notices.mkdir(parents=True, exist_ok=True)
    manifest = []
    for filename, (url, checksum) in LICENSES.items():
        fetch(cache / filename, url, checksum)
        shutil.copyfile(cache / filename, notices / filename)
        manifest.append(f"{checksum}  {url}")
    for name, (url, checksum, executable) in PACKAGES.items():
        archive = cache / url.rsplit("/", 1)[1]
        fetch(archive, url, checksum)
        extract(archive, bundle / "vendor" / name, executable)
        manifest.append(f"{checksum}  {url}")
    (notices / "SHA256SUMS.txt").write_text("\n".join(manifest) + "\n", encoding="ascii")
