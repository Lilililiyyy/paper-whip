import hashlib
import io
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from paper_whip import autostart, cli, desktop_startup


@pytest.fixture
def launcher(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import windows_launcher

    exe = tmp_path / "desktop/paper-whip-desktop.exe"
    dist = tmp_path / "desktop/dist"
    dist.mkdir(parents=True)
    (dist / "index.html").touch()
    exe.touch()
    for tool in windows_launcher.TOOLS.values():
        (tmp_path / tool).parent.mkdir(parents=True)
        (tmp_path / tool).touch()
    monkeypatch.setattr(windows_launcher, "PROJECT", tmp_path)
    monkeypatch.setattr(windows_launcher, "webview_installed", lambda: True)
    monkeypatch.setattr(desktop_startup, "DESKTOP_EXE", exe)
    monkeypatch.setattr(desktop_startup, "DESKTOP_DIST", dist)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    return windows_launcher


def test_windows_app_uses_per_user_data(launcher, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "main", lambda args: calls.append(args) or 0)
    assert launcher.start() == 0
    home = tmp_path / "Local/PaperWhip"
    assert home.is_dir()
    assert calls == [["--config", str(home / "config.yaml"), "desktop", "--start-activitywatch"]]


def test_incomplete_archive_explains_how_to_recover(launcher, tmp_path, monkeypatch):
    messages = []
    monkeypatch.setattr(launcher, "alert", messages.append)
    (tmp_path / "vendor/pandoc/pandoc.exe").unlink()
    assert launcher.start() == 1
    assert "Pandoc" in messages[-1] and "vendor" in messages[-1]
    desktop_startup.DESKTOP_EXE.unlink()
    assert launcher.start() == 1
    assert "解压" in messages[-1]
    assert not launcher.data_home().exists()


@pytest.mark.parametrize("self_test", [True, False])
def test_bundled_tools_are_first_on_path(launcher, tmp_path, monkeypatch, self_test):
    paths = []
    monkeypatch.setenv("PATH", "system")
    monkeypatch.chdir(tmp_path)
    if self_test:
        monkeypatch.setattr(sys, "argv", ["PaperWhip.exe", "--self-test"])
        monkeypatch.setitem(sys.modules, "windows_smoke", SimpleNamespace(
            check_bundle=lambda: paths.append(os.environ["PATH"])))
    else:
        monkeypatch.setattr(sys, "argv", ["PaperWhip.exe"])
        monkeypatch.setattr(launcher, "start", lambda: paths.append(os.environ["PATH"]) or 0)
    assert launcher.run() == 0
    assert paths[0].split(os.pathsep) == [str(tmp_path / "vendor/git/cmd"), str(tmp_path / "vendor/pandoc"), "system"]


@pytest.mark.parametrize("accept", [True, False])
def test_webview_open_requires_consent(launcher, monkeypatch, accept):
    opened = []
    dialog = SimpleNamespace(MessageBoxW=lambda *_: 6 if accept else 7)
    monkeypatch.setattr(launcher, "webview_installed", lambda: False)
    monkeypatch.setattr(launcher.ctypes, "windll", SimpleNamespace(user32=dialog), raising=False)
    monkeypatch.setattr(os, "startfile", opened.append, raising=False)
    assert launcher.start() == 1
    assert opened == ([launcher.WEBVIEW_URL] if accept else [])
    assert not launcher.data_home().exists()


@pytest.fixture
def vendor(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import windows_vendor

    return windows_vendor


def test_vendor_download_checks_before_publishing(vendor, tmp_path, monkeypatch):
    target = tmp_path / "cache" / "tool.zip"
    checksum = hashlib.sha256(b"expected").hexdigest()
    bodies = iter((b"incomplete", b"expected"))
    monkeypatch.setattr(vendor, "urlopen", lambda *_, **kwargs: io.BytesIO(next(bodies)))
    with pytest.raises(ValueError, match="SHA-256"):
        vendor.fetch(target, "https://example.org/tool.zip", checksum)
    assert not target.exists()
    vendor.fetch(target, "https://example.org/tool.zip", checksum)
    assert target.read_bytes() == b"expected"


def test_vendor_offline_cache_preserves_notices_and_checks_hashes(vendor, tmp_path, monkeypatch):
    archive = tmp_path / "tool.zip"
    with ZipFile(archive, "w") as package:
        package.writestr("tool-1.0/cmd/tool.exe", b"executable")
        package.writestr("tool-1.0/docs/NOTICE", b"notice")
    (tmp_path / "COPYING").write_bytes(b"license")
    monkeypatch.setattr(vendor, "LICENSES", {"COPYING": ("https://example.org/LICENSE", hashlib.sha256(b"license").hexdigest())})
    monkeypatch.setattr(vendor, "PACKAGES", {"tool": (
        "https://example.org/tool.zip", hashlib.sha256(archive.read_bytes()).hexdigest(), "cmd/tool.exe",
    )})
    monkeypatch.setattr(vendor, "urlopen", lambda *_: pytest.fail("unexpected network request"))
    target = tmp_path / "packaged"
    vendor.install(target, tmp_path)
    assert (target / "vendor/tool/cmd/tool.exe").read_bytes() == b"executable"
    assert (target / "vendor/tool/docs/NOTICE").read_bytes() == b"notice"
    assert (target / "licenses/vendor/COPYING").read_bytes() == b"license"
    assert "https://example.org/tool.zip" in (target / "licenses/vendor/SHA256SUMS.txt").read_text()
    archive.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="SHA-256"):
        vendor.install(tmp_path / "another", tmp_path)
    assert not (tmp_path / "another/vendor/tool").exists()


@pytest.mark.parametrize("name", ["../outside", "C:/outside", "dir\\..\\outside", "/outside", "extra/tool.exe"])
def test_vendor_refuses_unsafe_or_ambiguous_paths(vendor, tmp_path, name):
    archive = tmp_path / "tool.zip"
    with ZipFile(archive, "w") as package:
        package.writestr("tool.exe", b"test")
        package.writestr(name, b"unexpected")
    with pytest.raises(ValueError):
        vendor.extract(archive, tmp_path / "app", "tool.exe")
    assert not (tmp_path / "outside").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows startup task")
def test_packaged_startup_passes_packaged_flag(tmp_path, monkeypatch):
    script = tmp_path / "scripts/register_autostart.ps1"
    script.parent.mkdir()
    script.touch()
    monkeypatch.setattr(autostart, "FROZEN", True)
    monkeypatch.setattr(autostart, "PROJECT", tmp_path)
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        return autostart.subprocess.CompletedProcess(command, 0, '{"enabled":false}')

    monkeypatch.setattr(autostart.subprocess, "run", run)
    assert autostart.autostart_status(tmp_path / "config.yaml") == {"supported": True, "enabled": False}
    assert str(script) in commands[0]
    assert commands[0][-2:] == ["-Packaged", "-Status"]
