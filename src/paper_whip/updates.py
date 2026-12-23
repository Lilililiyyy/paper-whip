"""Opt-in, metadata-only release checks. The browser can only open fixed GitHub pages."""

import logging
import os
import re
from datetime import date, datetime
from pathlib import Path
from threading import Lock
from typing import Literal

import httpx
from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field

from .workspace import Workspace, _write


CURRENT_VERSION = "0.4.1"
REPOSITORY = "Lilililiyyy/paper-whip"
LATEST_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
PAGES = {
    "releases": f"https://github.com/{REPOSITORY}/releases",
    "feedback": f"https://github.com/{REPOSITORY}/issues/new/choose",
}
VERSION = r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}"
log = logging.getLogger(__name__)


class UpdateState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    automatic: bool = Field(default=False, strict=True)
    attempted_on: date | None = None
    latest: str | None = Field(default=None, pattern=f"^{VERSION}$")
    failed: bool = Field(default=False, strict=True)

    def public(self) -> dict:
        current = tuple(map(int, CURRENT_VERSION.split(".")))
        newer = bool(self.latest and tuple(map(int, self.latest.split("."))) > current)
        return {**self.model_dump(mode="json"), "current": CURRENT_VERSION, "available": newer}


class UpdateCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    automatic: bool = Field(strict=True)


class UpdateLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: Literal["releases", "feedback"]


def _read_state(path: Path) -> UpdateState:
    try:
        return UpdateState.model_validate_json(path.read_bytes())
    except FileNotFoundError:
        return UpdateState()
    except ValueError:
        # Corruption must never imply consent to contact GitHub.
        return UpdateState()
    except OSError:
        raise ValueError("无法读取本机的更新设置，请检查文件权限。") from None


def _save_state(path: Path, state: UpdateState) -> None:
    try:
        _write(path, state.model_dump_json().encode("utf-8"))
    except OSError:
        raise ValueError("无法保存更新设置，请检查数据目录的写入权限。") from None


def _get_latest() -> httpx.Response:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "Paper-Whip"}
    try:
        with httpx.Client(timeout=6, follow_redirects=False, trust_env=True) as client:
            return client.get(LATEST_URL, headers=headers)
    except (ImportError, ValueError, httpx.ProxyError):
        with httpx.Client(timeout=6, follow_redirects=False, trust_env=False) as client:
            return client.get(LATEST_URL, headers=headers)


def _latest() -> str:
    response = _get_latest()
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        raise ValueError("未获取到正式版本。")
    tag = data.get("tag_name")
    if not isinstance(tag, str) or not re.fullmatch(f"v?{VERSION}", tag):
        raise ValueError("无法识别版本号。")
    return tag.removeprefix("v")


def register_updates(app: FastAPI, workspace: Workspace, checked) -> None:
    lock = Lock()

    def update(*, automatic: bool | None = None, check: UpdateCheck | None = None):
        with lock:
            config = workspace.active().config
            path = config.data_dir / "updates.json"
            state = _read_state(path)
            if automatic is not None:
                state.automatic = automatic
                _save_state(path, state)
            if check is not None:
                today = datetime.now(config.tz).date()
                if check.automatic and (not state.automatic or state.attempted_on == today):
                    return state.public()
                # Reserve today's attempt before I/O, including crashes, timeouts and invalid responses.
                state.attempted_on = today
                state.failed = True
                _save_state(path, state)
                try:
                    state.latest = _latest()
                except httpx.HTTPStatusError as error:
                    log.warning("检查更新失败（HTTP %s）", error.response.status_code)
                    return state.public()
                except (httpx.HTTPError, ValueError) as error:
                    log.warning("检查更新失败（%s）", type(error).__name__)
                    return state.public()
                state.failed = False
                _save_state(path, state)
            return state.public()

    @app.get("/api/updates")
    def read_updates():
        return checked(update)

    @app.put("/api/updates")
    def set_automatic(change: UpdateCheck):
        return checked(lambda: update(automatic=change.automatic))

    @app.post("/api/updates/check")
    def check_updates(change: UpdateCheck):
        return checked(lambda: update(check=change))

    @app.post("/api/updates/open")
    def open_page(link: UpdateLink):
        def launch():
            try:
                os.startfile(PAGES[link.page])
            except (AttributeError, OSError):
                raise ValueError("无法打开默认浏览器。请在 GitHub 搜索 Lilililiyyy/paper-whip。") from None
            return {"ok": True}

        return checked(launch)
