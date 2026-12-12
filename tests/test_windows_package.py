import os
from pathlib import Path
import subprocess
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
    return windows_launcher


def test_windows_app_uses_per_user_data(launcher, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(launcher, "missing_dependencies", lambda: [])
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


def test_missing_dependencies_before_first_launch(launcher, monkeypatch):
    messages = []
    monkeypatch.setattr(launcher, "alert", messages.append)
    monkeypatch.setattr(launcher.shutil, "which", lambda name: None)
    monkeypatch.setattr(launcher, "webview_installed", lambda: False)
    assert launcher.start() == 1
    assert all(name in messages[0] for name in ("Git", "Pandoc", "WebView2", "Install-Dependencies.cmd", "Windows.txt"))
    assert not launcher.data_home().exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows dependency installer")
@pytest.mark.parametrize(("installed", "webview", "answers", "result", "expected_links", "expected_installs"), [
    (True, "123.0.0.1", None, 0, [], []),
    (False, "", None, 0, ["git-scm.com", "pandoc.org", "microsoft.com"], []),
    (True, "0.0.0.0", "N", 0, ["microsoft.com"], []),
    (False, "", "YYY", 0, [], ["Git.Git", "JohnMacFarlane.Pandoc", "Microsoft.EdgeWebView2Runtime"]),
    (False, "123.0.0.1", "YN", -2147024891, ["git-scm.com", "pandoc.org"], ["Git.Git"]),
])
def test_dependency_setup(tmp_path, installed, webview, answers, result, expected_links, expected_installs):
    # Exercise cmd, where and choice. Isolate all package manager and registry operations.
    env = {key: os.environ[key] for key in ("SystemRoot", "COMSPEC", "WINDIR", "PATHEXT")}
    env.update(LOCALAPPDATA=str(tmp_path), PATH=str(Path(env["SystemRoot"]) / "System32"))
    if installed:
        for name in ("git.exe", "pandoc.exe"):
            (tmp_path / name).touch()
    if answers is not None:
        winget = tmp_path / "Microsoft/WindowsApps/winget.exe"
        winget.parent.mkdir(parents=True)
        winget.touch()
    (tmp_path / "registry.cmd").write_text(f"@echo pv    REG_SZ    {webview}\n", encoding="ascii")
    (tmp_path / "installer.cmd").write_text(f"@echo INSTALL %6\n@exit /b {result}\n", encoding="ascii")
    source = Path(__file__).resolve().parents[1] / "scripts/Install-Dependencies.cmd"
    script = source.read_text(encoding="utf-8").replace("reg.exe query", "call registry.cmd query")
    script = script.replace('"%winget%" install', "call installer.cmd install")
    assert '"%winget%" install' not in script and "call installer.cmd install" in script
    (tmp_path / "setup.cmd").write_text(script, encoding="utf-8", newline="\r\n")
    run = subprocess.run([env["COMSPEC"], "/d", "/c", "setup.cmd"], cwd=tmp_path, env=env,
                         input=((answers or "") + " ").encode(), capture_output=True, timeout=15)
    output = run.stdout.decode("utf-8", errors="replace")
    assert run.returncode == int(bool(expected_links)), output
    assert output.count("https://") == len(expected_links)
    assert all(link in output for link in expected_links)
    installs = [line.removeprefix("INSTALL ") for line in output.splitlines() if line.startswith("INSTALL ")]
    assert installs == expected_installs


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
