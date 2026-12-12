"""Windowed entry point for the packaged app. Never reads the source checkout."""

import ctypes
import os
from pathlib import Path
import shutil
import sys
import traceback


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
    missing = [name for name in ("Git", "Pandoc") if not shutil.which(name.lower())]
    if not webview_installed():
        missing.append("Microsoft Edge WebView2 Runtime")
    return missing


def alert(message: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, message, "Paper Whip · 论文小皮鞭", 0x30)


def start() -> int:
    from paper_whip.cli import main
    from paper_whip.desktop_startup import DESKTOP_DIST, DESKTOP_EXE

    if not DESKTOP_EXE.is_file() or not (DESKTOP_DIST / "index.html").is_file():
        alert("缺少桌面组件。请重新安装应用，或解压完整的 ZIP 后运行 PaperWhip.exe。")
        return 1
    missing = missing_dependencies()
    if missing:
        alert("缺少以下组件\n\n" + "\n".join(missing) +
              "\n\n请从开始菜单打开 Install Dependencies，或双击程序目录中的 Install-Dependencies.cmd 逐项安装。"
              "\n也可以参考 Windows.txt 手动安装，然后重新登录 Windows。")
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
    if sys.argv[1:] == ["--self-test"]:
        try:
            from windows_smoke import check_bundle

            check_bundle()
            return 0
        except Exception:
            Path("self-test-error.log").write_text(traceback.format_exc(), encoding="utf-8")
            return 1
    try:
        return start()
    except Exception as error:
        alert(f"启动失败，请检查解压是否完整和当前用户的文件权限。\n\n{error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(run())
