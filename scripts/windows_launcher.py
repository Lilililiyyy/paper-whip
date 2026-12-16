"""Windowed entry point for the packaged app. Never reads the source checkout."""

import ctypes
import os
from pathlib import Path
import sys
import traceback


PROJECT = Path(sys.executable).resolve().parent
TOOLS = {"Git": "vendor/git/cmd/git.exe", "Pandoc": "vendor/pandoc/pandoc.exe"}
WEBVIEW_URL = "https://developer.microsoft.com/microsoft-edge/webview2/#download"


def use_private_tools() -> None:
    """Limit PATH changes to Paper Whip and its children, including the self-test."""
    private = [str((PROJECT / tool).parent) for tool in TOOLS.values()]
    os.environ["PATH"] = os.pathsep.join([*private, os.environ.get("PATH", "")]).rstrip(os.pathsep)


def data_home() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "PaperWhip"


def webview_installed() -> bool:
    import winreg

    key = r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, key, 0, winreg.KEY_READ | winreg.KEY_WOW64_32KEY) as client:
                version = winreg.QueryValueEx(client, "pv")[0]
                if version and version != "0.0.0.0":
                    return True
        except OSError:
            pass
    return False


def missing_dependencies() -> list[str]:
    return [name for name, tool in TOOLS.items() if not (PROJECT / tool).is_file()]


def offer_webview() -> None:
    answer = ctypes.windll.user32.MessageBoxW(
        None, "这台电脑缺少 Microsoft Edge WebView2 Runtime，桌面界面需要它才能显示。"
        "\n\n现在打开微软官方下载页吗？安装 Evergreen Runtime 后重新打开 Paper Whip 即可。",
        "Paper Whip 论文小皮鞭", 0x24,
    )
    if answer == 6:  # IDYES
        os.startfile(WEBVIEW_URL)


def alert(message: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, message, "Paper Whip 论文小皮鞭", 0x30)


def start() -> int:
    from paper_whip.cli import main
    from paper_whip.desktop_startup import DESKTOP_DIST, DESKTOP_EXE

    if not DESKTOP_EXE.is_file() or not (DESKTOP_DIST / "index.html").is_file():
        alert("缺少桌面组件。请重新安装应用，或解压完整的 ZIP 后运行 PaperWhip.exe。")
        return 1
    missing = missing_dependencies()
    if missing:
        alert("缺少内置组件 " + "、".join(missing) + "。请重新安装应用，或完整解压 ZIP（包括 vendor 目录）。")
        return 1
    if not webview_installed():
        offer_webview()
        return 1
    home = data_home()
    home.mkdir(parents=True, exist_ok=True)
    result = main(["--config", str(home / "config.yaml"), "desktop", "--start-activitywatch"])
    if result:
        alert(f"启动未完成。请检查配置、本机端口和日志。\n\n{home / '.paper-whip/paper-whip.log'}")
    return result


def run() -> int:
    # A development shell may have set paths to an unrelated front end.
    for key in ("PAPER_WHIP_DESKTOP_EXE", "PAPER_WHIP_DESKTOP_DIST"):
        os.environ.pop(key, None)
    use_private_tools()
    if sys.argv[1:] == ["--self-test"]:
        try:
            from windows_smoke import check_bundle

            check_bundle()
            return 0
        except Exception:
            Path("self-test-error.log").write_text(traceback.format_exc(), encoding="utf-8")
            return 1
    try:
        # Windows also searches the working directory before PATH for child executables.
        os.chdir(PROJECT)
        return start()
    except Exception as error:
        alert(f"启动失败，请检查解压是否完整和当前用户的文件权限。\n\n{error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(run())
