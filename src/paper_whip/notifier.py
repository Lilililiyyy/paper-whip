import logging
import re
import sys
from datetime import date
from urllib.parse import parse_qsl, urlsplit

import httpx

from .config import Settings

log = logging.getLogger(__name__)


def toast(title: str, message: str) -> None:
    if sys.platform != "win32":
        log.info("%s %s", title, message)
        return
    try:
        from winotify import Notification

        # winotify interpolates fields into a PowerShell toast template.
        def safe(value: str) -> str:
            return re.sub(r"[\x00-\x1f<>\"'`$&{}]", " ", value)

        Notification(app_id="Paper Whip", title=safe(title), msg=safe(message)).show()
    except (OSError, ValueError, ImportError) as error:
        log.warning("无法显示 Windows 通知（%s）", type(error).__name__)


def push_report(config: Settings, day: date, content: str) -> None:
    if config.webhook_kind is None or config.webhook_url is None:
        raise ValueError("请先设置 webhook_kind 和 WEBHOOK_URL")
    url = config.webhook_url.get_secret_value()
    endpoint = urlsplit(url)
    if (
        endpoint.scheme not in {"http", "https"}
        or not endpoint.hostname
        or endpoint.username
        or endpoint.password
        or endpoint.fragment
        or (endpoint.scheme == "http" and endpoint.hostname not in {"127.0.0.1", "localhost", "::1"})
    ):
        raise ValueError("Webhook 必须使用 HTTPS（本地测试可用回环 HTTP）")
    title = f"论文日报 {day.isoformat()}"
    text = content.encode("utf-8")[:3700].decode("utf-8", errors="ignore").rstrip()
    if len(text) < len(content):
        text += "\n\n（完整日报见本机归档）"
    try:
        if config.webhook_kind == "feishu":
            response = httpx.post(url, json={"msg_type": "text", "content": {"text": text}}, timeout=10)
        elif config.webhook_kind in {"wecom", "dingtalk"}:
            markdown = {"content": text} if config.webhook_kind == "wecom" else {"title": title, "text": text}
            response = httpx.post(url, json={"msgtype": "markdown", "markdown": markdown}, timeout=10)
        else:
            response = httpx.post(url, data={"title": title, "desp": text}, timeout=10)
        response.raise_for_status()
        body = response.json()
    except (httpx.HTTPError, ValueError) as error:
        raise RuntimeError(f"推送返回错误（{type(error).__name__}）") from None
    if not isinstance(body, dict):
        raise RuntimeError("推送响应格式无效")
    code = next((body[key] for key in ("code", "errcode", "StatusCode") if key in body), None)
    if code not in (0, "0"):
        raise RuntimeError("目标 Webhook 未确认收到日报")
