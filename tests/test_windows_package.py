from pathlib import Path
import sys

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
    monkeypatch.setattr(desktop_startup, "DESKTOP_EXE", exe)
    monkeypatch.setattr(desktop_startup, "DESKTOP_DIST", dist)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setattr(windows_launcher, "missing_dependencies", lambda: [])
    return windows_launcher


def test_windows_app_uses_per_user_data(launcher, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "main", lambda args: calls.append(args) or 0)
    assert launcher.start() == 0
    home = tmp_path / "Local/PaperWhip"
    assert home.is_dir()
    assert calls == [["--config", str(home / "config.yaml"), "desktop", "--start-activitywatch"]]


def test_incomplete_archive_explains_how_to_recover(launcher, monkeypatch):
    messages = []
    monkeypatch.setattr(launcher, "alert", messages.append)
    monkeypatch.setattr(launcher, "missing_dependencies", lambda: ["Pandoc"])
    assert launcher.start() == 1
    assert "Pandoc" in messages[-1] and "Install-Dependencies.cmd" in messages[-1]
    desktop_startup.DESKTOP_EXE.unlink()
    assert launcher.start() == 1
    assert "解压" in messages[-1]
    assert not launcher.data_home().exists()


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
