"""Local history and Save As actions bound to the selected workspace."""

from difflib import SequenceMatcher
from pathlib import Path
import re

from fastapi import FastAPI, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from .config import is_manuscript
from .workspace import PlanDocumentChanged, Workspace, paper_key


class SnapshotCopy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1, max_length=32767)
    file: str | None = None


class SnapshotNote(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    note: str = Field(max_length=120)


def _base_name(path: Path) -> str:
    # Version suffixes can be stacked, e.g. 论文_0316_导师修改版.docx.
    name = path.stem.casefold()
    while True:
        result = re.sub(r"[\s_.()（）-]*(?:v?\d+|导师修改版|修改版|新版|终稿|修订版|副本|最终版)$", "", name)
        if result == name:
            return name
        name = result


def latest_draft(selected: Path | None) -> str | None:
    """Suggest by filename and mtime only, without opening neighbouring documents."""
    if selected is None:
        return None
    try:
        newest = selected.stat().st_mtime_ns if selected.exists() else 0
        candidate = None
        stem = _base_name(selected)
        for item in selected.parent.iterdir():
            if item == selected or not is_manuscript(item) or item.is_symlink() or not item.is_file():
                continue
            if re.search(r"_恢复_\d{8}_\d{6}$", item.stem):
                continue
            alternative = _base_name(item)
            same_stem = len(stem) >= 2 and stem == alternative
            if not same_stem and SequenceMatcher(None, selected.stem.casefold(), item.stem.casefold()).ratio() < 0.8:
                continue
            stat = item.stat()
            if stat.st_mtime_ns > newest and stat.st_size:
                newest, candidate = stat.st_mtime_ns, str(item)
        return candidate
    except OSError:
        return None


def register_tracking(app: FastAPI, workspace: Workspace, checked) -> None:
    if workspace is None:
        return

    def selected(request: Request):
        services = workspace.active()
        if not services.config.tracked_path:
            raise ValueError("请先选择稿件或论文文件夹")
        key = request.headers.get("x-paper-whip-document")
        if (key or request.method != "GET") and key != paper_key(services.config):
            raise PlanDocumentChanged("跟踪的稿件已切换，请重新打开历史版本。")
        return services.tracker

    @app.get("/api/tracking/new-draft")
    def new_draft():
        source = workspace.active().config.paper_file
        return {"source": str(source) if source else None, "suggestion": latest_draft(source)}

    @app.get("/api/snapshots")
    def list_snapshots(request: Request, before: str | None = None, limit: int = Query(20, ge=1, le=50)):
        tracker = checked(selected, request)
        return checked(tracker.snapshots, before, limit)

    @app.put("/api/snapshots/{oid}/note")
    def update_note(oid: str, change: SnapshotNote, request: Request):
        with workspace.lock:
            tracker = checked(selected, request)
            checked(tracker.note_snapshot, oid, change.note)
        return {"note": change.note}

    @app.post("/api/snapshots/{oid}/export")
    def export_snapshot(oid: str, copy: SnapshotCopy, request: Request):
        with workspace.lock:
            tracker = checked(selected, request)
            checked(tracker.export_snapshot, oid, Path(copy.path), copy.file)
        return {"ok": True}
