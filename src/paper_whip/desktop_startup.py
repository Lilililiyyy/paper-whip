"""Launch the local Windows collector before opening Paper Whip."""

import ctypes
import logging
import os
from pathlib import Path
import subprocess
import sys

import httpx


log = logging.getLogger(__name__)
FROZEN = bool(getattr(sys, "frozen", False))
PROJECT = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parents[2]
DESKTOP_EXE = (PROJECT / "desktop" if FROZEN else PROJECT / ".tools/desktop-target/release") / "paper-whip-desktop.exe"
DESKTOP_DIST = PROJECT / "desktop/dist"


def _local_status(url: str) -> dict:
    try:
        response = httpx.get(url, timeout=1, trust_env=False)
        response.raise_for_status()
        status = response.json()
    except (httpx.HTTPError, ValueError):
        return {}
    return status if isinstance(status, dict) else {}


def paper_whip_running(port: int) -> bool:
    status = _local_status(f"http://127.0.0.1:{port}/api/desktop-health")
    return status.get("application") == "paper-whip" and status.get("workspace") is True


def _activitywatch_executable() -> Path | None:
    roots = [PROJECT / ".tools" / "activitywatch"]
    for name, relative in (
        ("ProgramFiles", "ActivityWatch"),
        ("ProgramFiles(x86)", "ActivityWatch"),
        ("LOCALAPPDATA", "Programs/ActivityWatch"),
    ):
        if base := os.getenv(name):
            roots.append(Path(base) / relative)
    return next((root / "aw-qt.exe" for root in roots if (root / "aw-qt.exe").is_file()), None)


def _activitywatch_process_exists() -> bool:
    system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    listing = subprocess.run(
        [system_root / "System32" / "tasklist.exe", "/FI", "IMAGENAME eq aw-qt.exe", "/FO", "CSV", "/NH"],
        capture_output=True, timeout=4, check=True, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return b'"aw-qt.exe",' in listing.stdout.lower()


def start_activitywatch(url: str) -> None:
    if sys.platform != "win32":
        return
    if _local_status(f"{url}/api/0/info").get("version"):
        return

    # A shortcut click and a login task can arrive before either process is ready.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.ReleaseMutex.argtypes = [ctypes.c_void_p]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    ctypes.set_last_error(0)
    mutex = kernel.CreateMutexW(None, True, r"Local\PaperWhipActivityWatchStartup")
    if not mutex:
        log.warning("无法锁定 ActivityWatch 启动入口。")
        return
    already_starting = ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS
    try:
        if already_starting or _activitywatch_process_exists():
            return
        executable = _activitywatch_executable()
        if executable is None:
            log.warning("未找到 ActivityWatch，请启动已安装的 ActivityWatch 后检查 %s。", url)
            return
        subprocess.Popen([executable], cwd=executable.parent, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        log.exception("启动 ActivityWatch 失败，继续打开 Paper Whip。")
    finally:
        if not already_starting:
            kernel.ReleaseMutex(mutex)
        kernel.CloseHandle(mutex)
