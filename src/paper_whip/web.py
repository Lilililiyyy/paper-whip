"""Loopback dashboard, workspace editor and desktop live updates."""

import asyncio
import logging
import os
import sqlite3
from collections import OrderedDict
from datetime import date, datetime, time, timedelta
from pathlib import Path
import socket
from threading import Lock, Thread
from time import monotonic
from urllib.parse import urlsplit, urlunsplit

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from markdown_it import MarkdownIt
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles
import uvicorn

from .activity_categories import ActivityCategory
from .activity_rules import ActivityRule
from .autostart import autostart_status
from .coach import line
from .coaching_web import register_coach
from .desktop_startup import DESKTOP_DIST
from .llm import ModelFailure
from .onboarding import OnboardingRequest
from .tracking import register_tracking
from .updates import register_updates
from .outline import MAX_OUTLINE_UPLOAD, extract_outline
from .planner import (
    PaperPlan,
    PlanRequest,
    RewriteRequest,
    SupplementRequest,
    chapter_progress,
    generate_plan,
    rewrite_points,
    supplement_plan,
)
from .progress import artifact_progress, progress
from .workspace import ActivityRuleConflict, PlanDocumentChanged, paper_key


STATIC_DIR = Path(__file__).with_name("static")
LOOPBACK = "127.0.0.1"
MARKDOWN = MarkdownIt("commonmark", {"html": False}).enable("table").disable("image")
log = logging.getLogger(__name__)


class ActivityRuleEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: ActivityRule | None
    previous: ActivityRule | None = None


class ActivityRuleUndo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=64)


class EnabledChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(strict=True)


class ActivityCategoryEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    categories: list[ActivityCategory]
    revision: int = Field(ge=0, strict=True)
    reassign: dict[str, str] = Field(default_factory=dict)
    assign_app: str | None = Field(default=None, min_length=1, max_length=400)


def _modified(path: Path) -> str | None:
    try:
        return str(path.stat().st_mtime_ns)
    except FileNotFoundError:
        return None


def create_app(config, tracker, reports, runtime=None, *, workspace=None, desktop_dist=None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=[LOOPBACK, "localhost"], www_redirect=False,
    )
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    if desktop_dist is None:
        desktop_dist = Path(os.environ.get("PAPER_WHIP_DESKTOP_DIST", DESKTOP_DIST))
    desktop_index = desktop_dist / "index.html"
    if desktop_index.is_file():
        app.mount("/desktop", StaticFiles(directory=desktop_dist), name="desktop")

    def same_origin(connection):
        origin = connection.headers.get("origin")
        return origin == "http://" + connection.headers.get("host", "")

    @app.middleware("http")
    async def protect_local_data(request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not same_origin(request):
            response = JSONResponse({"detail": "请从 Paper Whip 本机界面发起操作"}, status_code=403)
        else:
            response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        connect = "'self'"
        if workspace is not None:
            connect += f" ws://127.0.0.1:{config.web_port} ws://localhost:{config.web_port}"
        if request.url.path in {"/workspace", "/island"}:
            connect += " ipc: http://ipc.localhost"
        response.headers["Content-Security-Policy"] = (
            f"default-src 'none'; script-src 'self'; style-src 'self'; connect-src {connect}; img-src 'self' data:; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
        )
        return response

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/workspace", include_in_schema=False)
    @app.get("/island", include_in_schema=False)
    def desktop_page():
        if desktop_index.is_file():
            return FileResponse(desktop_index)
        return HTMLResponse("<html lang='zh-CN'><meta charset='utf-8'><title>Paper Whip</title><h1>规划界面尚未构建</h1><p>在 desktop 目录运行 pnpm install 和 pnpm build。</p><a href='/'>打开基础看板</a></html>", status_code=503)

    @app.get("/api/desktop-health")
    def health():
        return {"application": "paper-whip", "workspace": workspace is not None, "ui": desktop_index.is_file()}

    @app.get("/api/dashboard")
    def dashboard():
        services = None
        activity_revision = None
        if workspace is not None:
            with workspace.lock:
                services = workspace.active()
                activity_revision = workspace.revision
        active_config = services.config if services is not None else config
        active_tracker = services.tracker if services is not None else tracker
        active_reports = services.reports if services is not None else reports
        active_runtime = services.runtime if services is not None else runtime
        active_activity = (services.activity if services is not None else
                           getattr(active_runtime, "activity", None) or getattr(active_reports, "activity", None))
        now = datetime.now(active_config.tz)
        today = now.date()
        trend = []
        for state in active_tracker.history(today - timedelta(days=13), today):
            day = date.fromisoformat(state["date"])
            goal = progress(active_config, day, state["current"]["total"], state["previous"]["total"])
            trend.append({
                "date": day.isoformat(),
                "delta": goal["delta"] if state["last_snapshot"] else None,
                "current": goal["current"] if state["last_snapshot"] else None,
                "daily_goal": goal["daily_goal"] if state["last_snapshot"] else None,
                "days_to_deadline": goal["days_to_deadline"],
            })
        stats = {
            **state["current"],
            "sections": [
                {
                    **section,
                    "target": active_config.section_targets.get(
                        section.get("path"), active_config.section_targets.get(section["name"]),
                    ),
                }
                for section in state["current"]["sections"]
            ],
        }
        aw_url = urlsplit(active_config.aw_url)
        aw_timeline = aw_url._replace(path=aw_url.path.rstrip("/") + "/", query="", fragment="/timeline")
        status = active_runtime.status() if active_runtime is not None else None
        paper_file = getattr(active_config, "tracked_path", getattr(active_config, "paper_file", None))
        return {
            "date": today.isoformat(),
            "goal": goal,
            "production": artifact_progress(active_config, today, state["current"], state["previous"]),
            "stats": stats,
            "last_snapshot": state["last_snapshot"],
            "assets_added": len(state["assets_added"]),
            "trend": trend,
            "reports": active_reports.list_dates(),
            "reports_revision": _modified(active_reports.directory) if services is not None else None,
            "aw_timeline": urlunsplit(aw_timeline),
            "status": status,
            "directory_mode": getattr(active_config, "directory_mode", False),
            "paper_file": str(paper_file) if paper_file else None,
            "document_id": paper_key(active_config) if paper_file else None,
            "focus": workspace.focus(services, now, status) if services is not None else {},
            "activity_categories": [group.as_dict() for group in getattr(active_activity, "categories", ())],
            "activity_revision": activity_revision,
            "chapters": chapter_progress(services.plan, stats["sections"]) if services is not None else [],
        }

    @app.get("/api/reports/{day}", response_class=HTMLResponse)
    def report(day: date):
        current = workspace.active().reports if workspace is not None else reports
        content = current.read(day)
        if content is None:
            raise HTTPException(404, "没有找到这一天的日报")
        return MARKDOWN.render(content)

    if workspace is None:
        return app

    activity_history_cache = OrderedDict()
    history_lock = Lock()

    @app.get("/api/progress/history")
    def writing_history(days: int = Query(91, ge=1, le=183)):
        services = workspace.active()
        today = datetime.now(services.config.tz).date()
        start = today - timedelta(days=days - 1)
        rows = []
        for state in services.tracker.history(start, today):
            current, previous = state["current"], state["previous"]
            day = date.fromisoformat(state["date"])
            production = artifact_progress(services.config, day, current, previous)
            rows.append({"date": state["date"], "words": current["total"] - previous["total"],
                         "images": current["images"] - previous["images"],
                         "tables": current["tables"] - previous["tables"],
                         "snapshots": state["snapshots"],
                         "today": production["today"] if state["last_snapshot"] else None})
        progressed = any(rows[-1][key] > 0 for key in ("words", "images", "tables"))
        return {"days": rows, "document_id": paper_key(services.config),
                "quote": line(services.config, "progress" if progressed else "rest", public=True)}

    @app.get("/api/activity/history")
    def activity_history(days: int = Query(14, ge=1, le=31)):
        services = workspace.active()
        now = datetime.now(services.config.tz)
        status = services.runtime.status()
        key = (services.activity, status["supervision_revision"], now.date(), days)
        with history_lock:
            cached = activity_history_cache.get(key)
            if cached and monotonic() - cached[0] < 30:
                return cached[1]
        start = datetime.combine(now.date() - timedelta(days=days - 1), time.min, now.tzinfo)
        intervals = services.runtime.supervision.intervals(start, now)
        data = {**services.activity.daily_totals(now, days, intervals=intervals),
                "activity_categories": [group.as_dict() for group in services.activity.categories]}
        with history_lock:
            activity_history_cache[key] = (monotonic(), data)
            activity_history_cache.move_to_end(key)
            if len(activity_history_cache) > 4:
                activity_history_cache.popitem(last=False)
        return data

    def signature():
        services = workspace.active()
        # Reads the mutable ref metadata only. Avoid reparsing every historical revision on every tick.
        ref = services.tracker.repo / "refs" / "heads" / "paper-whip"
        packed = services.tracker.repo / "packed-refs"
        return (workspace.revision, datetime.now(services.config.tz).date(), _modified(ref), _modified(packed),
                services.runtime.status(), _modified(services.reports.directory))

    def foreground_category():
        return workspace.active().runtime.foreground_category()

    @app.websocket("/api/live")
    async def live(socket: WebSocket):
        if not same_origin(socket):
            await socket.close(code=1008)
            return
        await socket.accept()
        previous = None
        include_foreground = socket.query_params.get("foreground") == "1"
        previous_foreground = object()
        interval = 0.5 if include_foreground else 0.75
        last_error: tuple[tuple[str, str], float] | None = None

        def warn_once(label: str, error: Exception) -> None:
            nonlocal last_error
            kind = type(error).__name__
            key = (label, kind)
            now = monotonic()
            if last_error is None or last_error[0] != key or now - last_error[1] >= 30:
                log.warning("%s，稍后重试（%s）", label, kind)
                last_error = (key, now)

        try:
            while True:
                payload = None
                next_signature = previous
                try:
                    current = await run_in_threadpool(signature)
                    if current != previous:
                        payload = await run_in_threadpool(dashboard)
                        next_signature = current
                except (RuntimeError, OSError, sqlite3.Error) as error:
                    warn_once("实时看板读取暂时失败", error)
                if payload is not None:
                    await socket.send_json(payload)
                    previous = next_signature
                if include_foreground:
                    try:
                        category = await run_in_threadpool(foreground_category)
                    except (RuntimeError, OSError, sqlite3.Error) as error:
                        warn_once("前台活动读取暂时失败", error)
                    else:
                        if category != previous_foreground:
                            await socket.send_json({"type": "foreground", "category": category})
                            previous_foreground = category
                try:
                    message = await asyncio.wait_for(socket.receive(), timeout=interval)
                except asyncio.TimeoutError:
                    continue
                if message["type"] == "websocket.disconnect":
                    return
        except WebSocketDisconnect:
            return

    def checked(action, *args):
        try:
            return action(*args)
        except ValidationError as error:
            first = error.errors(include_input=False, include_context=False, include_url=False)[0]
            raise HTTPException(422, ".".join(map(str, first["loc"])) + " " + first["msg"]) from None
        except (ActivityRuleConflict, PlanDocumentChanged) as error:
            raise HTTPException(409, str(error)) from None
        except ModelFailure:
            raise
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except RuntimeError as error:
            raise HTTPException(502, str(error)) from None

    register_tracking(app, workspace, checked)
    register_coach(app, workspace, checked)
    register_updates(app, workspace, checked)

    @app.get("/api/onboarding")
    def onboarding_options():
        return workspace.onboarding_options()

    @app.post("/api/onboarding")
    def finish_onboarding(payload: OnboardingRequest):
        return checked(workspace.finish_onboarding, payload)

    @app.post("/api/onboarding/open-demo")
    def open_onboarding_demo():
        return checked(workspace.open_onboarding_demo)

    @app.get("/api/settings")
    def read_settings():
        return workspace.public_settings()

    autostart_lock = Lock()

    @app.get("/api/settings/autostart")
    def read_autostart():
        with autostart_lock:
            return checked(autostart_status, workspace.path)

    @app.post("/api/settings/autostart")
    def update_autostart(change: EnabledChange):
        with autostart_lock:
            return checked(autostart_status, workspace.path, change.enabled)

    @app.get("/api/activity/recent")
    def recent_activity():
        services = workspace.active()
        return services.activity.recent(datetime.now(services.config.tz))

    @app.get("/api/activity/unclassified")
    def unclassified_activity():
        services = workspace.active()
        return services.activity.unclassified(datetime.now(services.config.tz))

    @app.get("/api/activity/review")
    def review_activity():
        services = workspace.active()
        return services.activity.review(datetime.now(services.config.tz))

    @app.get("/api/activity/categories")
    def read_activity_categories():
        return workspace.public_activity_categories()

    @app.post("/api/activity/categories")
    def update_activity_categories(edit: ActivityCategoryEdit):
        return checked(workspace.save_activity_categories, edit.categories, edit.revision, edit.reassign, edit.assign_app)

    @app.post("/api/activity/rules")
    def update_activity_rule(rule: ActivityRule):
        return checked(workspace.save_activity_rule, rule)

    @app.post("/api/activity/rules/preview")
    def preview_activity_rule(edit: ActivityRuleEdit):
        return checked(workspace.preview_activity_rule, edit.rule, edit.previous)

    @app.post("/api/activity/rules/change")
    def change_activity_rule(edit: ActivityRuleEdit):
        return checked(workspace.change_activity_rule, edit.rule, edit.previous)

    @app.post("/api/activity/rules/undo")
    def undo_activity_rule(undo: ActivityRuleUndo):
        return checked(workspace.undo_activity_rule, undo.token)

    @app.put("/api/settings")
    def update_settings(patch: dict):
        return checked(workspace.save_settings, patch)

    @app.post("/api/settings/test-llm")
    def test_llm(patch: dict):
        checked(workspace.test_model, patch)
        return {"ok": True}

    @app.post("/api/settings/test-webhook")
    def test_webhook(patch: dict):
        checked(workspace.test_webhook, patch)
        return {"ok": True}

    @app.get("/api/plan")
    def read_plan():
        return workspace.active().plan

    @app.put("/api/plan")
    def save_plan(plan: PaperPlan, request: Request):
        return checked(workspace.save_plan, plan, request.headers.get("x-paper-whip-document"))

    @app.exception_handler(ModelFailure)
    async def model_failure(_request: Request, error: ModelFailure):
        return JSONResponse({"detail": str(error), "code": error.code}, status_code=error.status)

    @app.post("/api/plan/import")
    async def import_outline(request: Request):
        media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if media_type not in {"", "application/octet-stream", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}:
            raise HTTPException(415, "请选择 Word 大纲文件（.docx）。")
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_OUTLINE_UPLOAD:
                raise HTTPException(413, "Word 大纲文件最大支持 20 MB。")
            data.extend(chunk)
        return await run_in_threadpool(checked, extract_outline, bytes(data))

    @app.post("/api/plan/generate")
    def draft(payload: PlanRequest, request: Request):
        services = workspace.active()
        if not services.model.enabled:
            raise HTTPException(422, "请先在设置中填写模型和 API 密钥")
        today = datetime.now(services.config.tz).date()
        sections = []
        if payload.use_current_document:
            if not services.config.tracked_path:
                raise HTTPException(422, "先选择要追踪的 Word 文档")
            if request.headers.get("x-paper-whip-document") != paper_key(services.config):
                raise HTTPException(409, "已切换 Word 文档。刷新写作台后重试。")
            sections = services.tracker.day(today, include_diff=False)["current"]["sections"]
        return checked(generate_plan, services.model, payload, sections, today)

    @app.post("/api/plan/supplement")
    def supplement(payload: SupplementRequest, request: Request):
        services = workspace.active()
        document_id = paper_key(services.config)
        if services.config.tracked_path and request.headers.get("x-paper-whip-document") != document_id:
            raise HTTPException(409, "已切换 Word 文档。刷新写作台后重试。")
        draft = checked(supplement_plan, services.model, payload, datetime.now(services.config.tz).date())
        if paper_key(workspace.active().config) != document_id:
            raise HTTPException(409, "已切换 Word 文档。刷新写作台后重试。")
        return draft

    @app.post("/api/plan/rewrite")
    def rewrite(request: RewriteRequest):
        services = workspace.active()
        if not services.model.enabled:
            raise HTTPException(422, "请先在设置中填写模型和 API 密钥")
        if request.chapter_index >= len(request.plan.chapters):
            raise HTTPException(422, "所选章节不存在")
        return {"points": checked(rewrite_points, services.model, request.plan, request.plan.chapters[request.chapter_index])}

    @app.post("/api/control/supervision")
    def change_supervision(change: EnabledChange, request: Request):
        with workspace.lock:
            services = workspace.active()
            key = request.headers.get("x-paper-whip-document")
            if key and key != paper_key(services.config):
                raise HTTPException(409, "稿件已切换，请重新操作。")
            if change.enabled and not services.config.tracked_path:
                raise HTTPException(422, "先选择要追踪的 Word 文档")
            if not workspace.running:
                raise HTTPException(409, "后台监控尚未启动")
            checked(services.runtime.set_supervision, change.enabled)
        return {"ok": True}

    @app.post("/api/control/{action}")
    def control(action: str):
        services = workspace.active()
        commands = {"snapshot": services.tracker.scan, "report": services.runtime.request_report,
                    "summary": services.runtime.request_report, "open-reports": workspace.open_reports}
        if action not in commands:
            raise HTTPException(404, "未知操作")
        if action in {"snapshot", "report", "summary"} and not services.config.tracked_path:
            raise HTTPException(422, "先选择要追踪的 Word 文档")
        if action in {"report", "summary"} and not workspace.running:
            raise HTTPException(409, "后台监控尚未启动")
        checked(commands[action])
        return {"ok": True}

    return app


class WebServer:
    def __init__(self, config, tracker, reports, runtime=None, *, workspace=None):
        self.port = config.web_port
        self.server = uvicorn.Server(uvicorn.Config(
            create_app(config, tracker, reports, runtime, workspace=workspace),
            host=LOOPBACK,
            port=self.port,
            access_log=False,
            proxy_headers=False,
            log_config=None,
            timeout_graceful_shutdown=3,
        ))
        self.thread: Thread | None = None

    def serve(self) -> None:
        self.server.run()

    def start(self) -> None:
        if self.thread is not None and self.thread.is_alive():
            return
        # Bind here so a port collision is reported to the caller.
        listener = socket.create_server((LOOPBACK, self.port))
        self.server.started = False
        self.server.should_exit = False

        def run():
            with listener:
                self.server.run(sockets=[listener])

        self.thread = Thread(target=run, name="paper-whip-dashboard", daemon=True)
        self.thread.start()
        deadline = monotonic() + 5
        while self.thread.is_alive() and monotonic() < deadline:
            if self.server.started:
                return
            self.thread.join(0.02)
        self.stop()
        raise RuntimeError("本地看板启动失败")

    def stop(self) -> None:
        if self.thread is not None:
            self.server.should_exit = True
            self.thread.join(timeout=5)
