"""Read and update the user's Windows logon task for Paper Whip."""

import json
import os
from pathlib import Path
import subprocess
import sys

from .desktop_startup import FROZEN, PROJECT


def autostart_status(config_path: Path, enabled: bool | None = None) -> dict[str, bool]:
    script = PROJECT / "scripts" / "register_autostart.ps1"
    windows = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    powershell = windows / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    if sys.platform != "win32" or not script.is_file() or not powershell.is_file():
        if enabled is not None:
            raise RuntimeError("此环境不支持 Windows 登录自启动。")
        return {"supported": False, "enabled": False}

    command = [
        str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
        "-File", str(script), "-Config", str(config_path.resolve()), "-Json",
    ]
    if FROZEN:
        command.append("-Packaged")
    if enabled is None:
        command.append("-Status")
    elif not enabled:
        command.append("-Remove")
    try:
        result = subprocess.run(command, capture_output=True, timeout=15, encoding="utf-8",
                                errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode == 3:
            raise RuntimeError("已有另一个配置的 Paper Whip 登录任务。")
        result.check_returncode()
        active = json.loads(result.stdout)["enabled"]
        if type(active) is not bool:
            raise ValueError("invalid autostart response")
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
        operation = "读取" if enabled is None else "更改"
        raise RuntimeError(f"无法{operation} Windows 登录自启动，请检查任务计划程序。") from error
    return {"supported": True, "enabled": active}
