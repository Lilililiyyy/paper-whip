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
    roots = [PROJECT / "vendor" / "activitywatch"]
    if not FROZEN:
        roots.append(PROJECT / ".tools" / "activitywatch")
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


def _start_private_collector(executable: Path):
    """Own exactly the bundled process tree, even if the launcher exits unexpectedly."""
    import _winapi
    from ctypes import wintypes
    from contextlib import ExitStack

    class BasicLimits(ctypes.Structure):
        _fields_ = [
            ("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
            ("flags", wintypes.DWORD), ("working_set_min", ctypes.c_size_t),
            ("working_set_max", ctypes.c_size_t), ("active_limit", wintypes.DWORD),
            ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD),
        ]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [("basic", BasicLimits), ("io_counters", ctypes.c_uint64 * 6),
                    ("memory_limits", ctypes.c_size_t * 4)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.ResumeThread.argtypes = [wintypes.HANDLE]
    kernel.ResumeThread.restype = wintypes.DWORD
    with ExitStack() as cleanup:
        job = kernel.CreateJobObjectW(None, None)
        if not job:
            raise ctypes.WinError(ctypes.get_last_error())
        cleanup.callback(_winapi.CloseHandle, job)
        limits = ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise ctypes.WinError(ctypes.get_last_error())
        # Suspend until assigned. Otherwise the collector could spawn an unowned watcher.
        process, thread, _, _ = _winapi.CreateProcess(
            str(executable), subprocess.list2cmdline([str(executable)]), None, None, False,
            subprocess.CREATE_NO_WINDOW | 0x4, {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
            str(executable.parent), subprocess.STARTUPINFO(),
        )
        try:
            if not kernel.AssignProcessToJobObject(job, process):
                error = ctypes.WinError(ctypes.get_last_error())
                _winapi.TerminateProcess(process, 1)
                raise error
            if kernel.ResumeThread(thread) == 0xFFFFFFFF:
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            _winapi.CloseHandle(thread)
            _winapi.CloseHandle(process)
        return cleanup.pop_all()


def start_activitywatch(url: str):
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
        if executable.parent == PROJECT / "vendor" / "activitywatch":
            return _start_private_collector(executable)
        subprocess.Popen([executable], cwd=executable.parent, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        log.exception("启动 ActivityWatch 失败，继续打开 Paper Whip。")
    finally:
        if not already_starting:
            kernel.ReleaseMutex(mutex)
        kernel.CloseHandle(mutex)
