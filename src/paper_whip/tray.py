import os
import sys
import webbrowser
from threading import Event, Thread

from .web import WebServer


def run_tray(config, tracker, reports, runtime, *, workspace=None):
    if sys.platform != "win32":
        raise RuntimeError("系统托盘模式需要 Windows，其他平台可以运行 watch 或 web")
    import pystray
    from PIL import Image, ImageDraw

    def badge(color):
        image = Image.new("RGBA", (64, 64))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((3, 3, 61, 61), radius=13, fill=color)
        draw.rounded_rectangle((16, 12, 47, 52), radius=4, outline="white", width=4)
        draw.line((23, 24, 40, 24), fill="white", width=3)
        draw.line((23, 32, 40, 32), fill="white", width=3)
        draw.line((23, 40, 34, 40), fill="white", width=3)
        return image

    def open_dashboard():
        path = "/workspace" if workspace is not None else "/"
        webbrowser.open(f"http://127.0.0.1:{config.web_port}{path}")

    def current_runtime():
        return workspace.active().runtime if workspace is not None else runtime

    def open_reports():
        os.startfile(workspace.active().reports.directory if workspace is not None else reports.directory)

    def open_activity():
        webbrowser.open(workspace.active().config.aw_url if workspace is not None else config.aw_url)

    def supervision_label(_):
        return "停止监督" if current_runtime().status()["supervision_enabled"] else "开启监督"

    def can_toggle(_):
        current = current_runtime()
        return current.status()["supervision_enabled"] or bool(
            current.config.tracked_path or not current.config.single_document_only
        )

    menu = pystray.Menu(
        pystray.MenuItem("打开论文看板", open_dashboard, default=True),
        pystray.MenuItem(supervision_label, lambda: current_runtime().toggle_supervision(), enabled=can_toggle),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("总结今日", lambda: current_runtime().request_report()),
        pystray.MenuItem("查看日报文件夹", open_reports),
        pystray.MenuItem("打开 ActivityWatch", open_activity),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("退出 Paper Whip", lambda icon: icon.stop()),
    )
    icon = pystray.Icon("paper-whip", badge("#687482"), "Paper Whip", menu)
    done = Event()
    update_thread = None

    def refresh():
        last = None
        while not done.is_set():
            current = current_runtime()
            status = current.status()
            group = next((group for group in current.activity.categories if group.id == status["category"]), None)
            color, label = (group.color, group.name) if group else ("#687482", "等待活动数据")
            if not status["supervision_enabled"]:
                color, label = "#ad453e", "监督未开启"
            if (color, label) != last:
                icon.icon = badge(color)
                icon.title = f"Paper Whip · {label}"
                icon.update_menu()
                last = color, label
            done.wait(2)

    def setup(tray_icon):
        nonlocal update_thread
        tray_icon.visible = True
        update_thread = Thread(target=refresh, daemon=True)
        update_thread.start()

    server = WebServer(config, tracker, reports, runtime, workspace=workspace)
    lifecycle = workspace if workspace is not None else runtime
    lifecycle.start()
    try:
        server.start()
        icon.run(setup)
    finally:
        done.set()
        if update_thread is not None:
            update_thread.join(timeout=3)
        try:
            server.stop()
        finally:
            lifecycle.stop()
