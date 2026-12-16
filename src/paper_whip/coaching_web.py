"""Workspace-only controls for the floating coach and local sprint settlements."""
from datetime import datetime, timedelta

from fastapi import HTTPException, Request
from pydantic import AwareDatetime, BaseModel, Field

from .coach import BUILTIN, Phrases, Presentation, line, read_phrases
from .workspace import _write, paper_key


class AlertCorrection(BaseModel):
    id: str = Field(min_length=1, max_length=96)


class SprintResult(BaseModel):
    started: AwareDatetime
    ended: AwareDatetime
    baseline: int = Field(ge=0)


def focus_ratio(activity, seconds):
    observed = sum(value for key, value in seconds.items() if key not in {"unknown", "afk"})
    if not observed:
        return None
    return sum(value for key, value in seconds.items() if activity.role(key) in {"writing", "work"}) / observed


def register_coach(app, workspace, checked):
    def current(request):
        services = workspace.active()
        if not services.config.tracked_path or request.headers.get("x-paper-whip-document") != paper_key(services.config):
            raise HTTPException(409, "稿件已切换，请重新操作。")
        return services

    def persist(name, model):
        try:
            _write(workspace.base.data_dir / name, model.model_dump_json(indent=2).encode("utf-8"))
        except OSError:
            raise HTTPException(500, "请检查数据目录的写入权限。") from None

    @app.put("/api/presentation")
    def presentation(display: Presentation):
        with workspace.lock:
            persist("presentation.json", display)
            workspace.active().runtime.change_presentation(display)
        return display

    @app.get("/api/phrases")
    def phrases():
        config = workspace.active().config
        custom = read_phrases(config.data_dir)
        return {"custom": custom, "example": BUILTIN[config.persona]}

    @app.put("/api/phrases")
    def save_phrases(custom: Phrases):
        with workspace.lock:
            persist("phrases.json", custom)
        return {"ok": True}

    @app.post("/api/coach/research")
    def correct_alert(change: AlertCorrection, request: Request):
        with workspace.lock:
            services = current(request)
            rule = checked(services.runtime.alert_rule, change.id)
            result = checked(workspace.change_activity_rule, rule, None)
            return {"undo_token": result["undo_token"]}

    @app.post("/api/coach/sprint")
    def settle(sprint: SprintResult, request: Request):
        services = current(request)
        config = services.config
        now = datetime.now(config.tz)
        start, stop = sprint.started.astimezone(config.tz), min(sprint.ended.astimezone(config.tz), now)
        if stop < start or stop - start > timedelta(days=7):
            raise HTTPException(422, "冲刺时间无效，请重新开始。")
        latest = services.tracker.day(stop.date(), include_diff=False, as_of=stop)
        windows = services.runtime.supervision.intervals(start, stop)
        ratio = None
        if windows:
            data = services.activity.get(start, stop, intervals=windows)
            if data["available"]:
                ratio = focus_ratio(services.activity, data["seconds"])
        return {"words": latest["current"]["total"] - sprint.baseline, "focus": ratio,
                "message": line(config, "sprint", public=services.runtime.presentation.privacy)}
