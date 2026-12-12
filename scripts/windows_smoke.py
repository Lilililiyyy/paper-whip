"""Exercise bundled Python, DOCX, Git, Pandoc and local HTTP without opening a GUI."""

from datetime import datetime
from pathlib import Path
import re
import socket
from tempfile import TemporaryDirectory

from docx import Document
import httpx
from openai import OpenAI

from paper_whip.config import Settings
from paper_whip.desktop_startup import DESKTOP_EXE, FROZEN, PROJECT
from paper_whip.web import WebServer
from paper_whip.workspace import Workspace


def check_bundle() -> None:
    if not FROZEN or not DESKTOP_EXE.is_file() or not (PROJECT / "scripts/register_autostart.ps1").is_file():
        raise RuntimeError("Packaged desktop files unavailable")
    with OpenAI(api_key="test", base_url="http://127.0.0.1/") as client:
        # Resolve lazy SDK imports without issuing an API request.
        if not callable(client.chat.completions.create):
            raise RuntimeError("OpenAI client unavailable")
    with TemporaryDirectory(prefix="paper-whip-") as folder:
        root = Path(folder)
        sample = root / "演示 稿.docx"
        doc = Document()
        doc.add_paragraph("仅供测试")
        doc.save(sample)
        with socket.create_server(("127.0.0.1", 0)) as listener:
            port = listener.getsockname()[1]
        config = Settings(paper_file=sample, data_dir=root / ".paper-whip", reports_dir=root / "reports",
                          web_port=port, aw_url="http://127.0.0.1:1", toast_enabled=False)
        workspace = Workspace(root / "config.yaml", config)
        services = workspace.active()
        if services.tracker.scan() != 1:
            raise RuntimeError("DOCX snapshot failed")
        day = datetime.now(config.tz).date()
        report = services.reports.generate(day, use_ai=False).read_text(encoding="utf-8")
        if "本地规则复盘" not in report or "今日净增" not in report:
            raise RuntimeError("Local daily report unavailable")
        server = WebServer(config, services.tracker, services.reports, services.runtime, workspace=workspace)
        server.start()
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as http:
                if not http.get("/api/desktop-health").raise_for_status().json()["ui"]:
                    raise RuntimeError("Desktop UI unavailable")
                for route in ("/", "/static/dashboard.js", "/island", "/workspace"):
                    http.get(route).raise_for_status()
                assets = re.findall(r'"/desktop/assets/[^"]+"', http.get("/workspace").text)
                if not assets:
                    raise RuntimeError("No UI assets found")
                for asset in assets:
                    http.get(asset.strip('"')).raise_for_status()
        finally:
            server.stop()
