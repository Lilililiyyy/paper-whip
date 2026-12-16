import argparse
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import date, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import Event

import yaml
from pydantic import ValidationError

from .activity_categories import academic_categories
from .activity import Activity
from .config import Settings, load_settings
from .docx_tracker import Tracker
from .llm import LanguageModel
from .report import Reports
from .runtime import Runtime
from .supervision import Supervision
from .planner import PlanStore
from .workspace import Workspace, document_settings, paper_key

log = logging.getLogger(__name__)


def _print(message, *, error=False):
    stream = sys.stderr if error else sys.stdout
    if stream is not None:
        try:
            print(message, file=stream)
        except UnicodeEncodeError:
            print(str(message).encode(stream.encoding or "utf-8", errors="replace").decode(stream.encoding or "utf-8"), file=stream)


def _json(data):
    _print(json.dumps(data, ensure_ascii=False, indent=2))


def _init(path, args):
    paper_file = args.paper_file.expanduser().resolve() if args.paper_file else None
    paper_dir = args.paper_dir.expanduser().resolve() if args.paper_dir else paper_file.parent
    if paper_file and not paper_file.is_file():
        raise ValueError(f"论文文档不存在：{paper_file}")
    if not paper_dir.is_dir():
        raise ValueError(f"论文目录不存在：{paper_dir}")
    settings = Settings(paper_dir=paper_dir, paper_file=paper_file, target_words=args.target_words,
                        deadline=args.deadline, timezone=args.timezone, activity_categories=academic_categories("general"))
    path.parent.mkdir(parents=True, exist_ok=True)
    content = settings.model_dump(mode="json", exclude={"llm_model", "llm_base_url"})
    with path.open("x", encoding="utf-8") as stream:
        stream.write(yaml.safe_dump(content, sort_keys=False, allow_unicode=True))
    try:
        with path.with_name(".env").open("x", encoding="utf-8") as stream:
            stream.write("LLM_API_KEY=\nLLM_BASE_URL=https://api.openai.com/v1\nLLM_MODEL=\nWEBHOOK_URL=\n")
    except FileExistsError:
        pass
    _print(f"配置已建立 {path}")
    return 0


def _configure_logging(config):
    config.data_dir.mkdir(parents=True, exist_ok=True)
    handlers = [RotatingFileHandler(config.data_dir / "paper-whip.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s", handlers=handlers, force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def _arg_parser():
    parser = argparse.ArgumentParser(prog="paper-whip", description="Windows Word 论文进度监督与每日复盘")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"), help="配置文件路径（默认 config.yaml）")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="建立 config.yaml 和 .env")
    source = init.add_mutually_exclusive_group(required=True)
    source.add_argument("--paper-file", type=Path, help="选择要追踪的一个 Word 文档")
    source.add_argument("--paper-dir", type=Path, help="兼容旧版目录追踪")
    init.add_argument("--target-words", type=int)
    init.add_argument("--deadline", type=date.fromisoformat)
    init.add_argument("--timezone", default="Asia/Shanghai")
    commands.add_parser("doctor", help="检测依赖、目录和 ActivityWatch")
    commands.add_parser("check-aw", help="检查本机 ActivityWatch 采集器")
    commands.add_parser("snapshot", help="扫描论文目录并保存快照")
    stats = commands.add_parser("stats", help="查看指定日期的本地统计")
    stats.add_argument("--date", type=date.fromisoformat)
    report = commands.add_parser("report", help="生成或刷新指定日期的日报")
    report.add_argument("--date", type=date.fromisoformat)
    report.add_argument("--no-ai", action="store_true", help="使用本地日报模板")
    report.add_argument("--push", action="store_true", help="向已配置的 Webhook 推送一次")
    commands.add_parser("watch", help="在当前终端运行后台监控")
    commands.add_parser("web", help="单独打开只读本机看板服务")
    commands.add_parser("tray", help="运行 Windows 托盘、后台监控和看板")
    desktop = commands.add_parser("desktop", help="启动桌面悬浮看板和规划台")
    desktop.add_argument("--start-activitywatch", action="store_true", help="通过统一入口启动 ActivityWatch")
    commands.add_parser("desktop-backend", help="运行桌面看板使用的本机服务")
    return parser


def _wait():
    event = Event()
    while not event.wait(1):
        pass


def _run_workspace(path, config, mode):
    from .desktop_startup import DESKTOP_DIST, DESKTOP_EXE, PROJECT
    from .web import WebServer

    workspace = Workspace(path, config)
    services = workspace.active()
    executable = Path(os.environ.get("PAPER_WHIP_DESKTOP_EXE", DESKTOP_EXE))
    dist = Path(os.environ.get("PAPER_WHIP_DESKTOP_DIST", DESKTOP_DIST))
    if mode == "tray" or (mode == "desktop" and not (executable.is_file() and (dist / "index.html").is_file())):
        from .tray import run_tray

        run_tray(config, services.tracker, services.reports, services.runtime, workspace=workspace)
        return
    server = WebServer(config, services.tracker, services.reports, services.runtime, workspace=workspace)
    workspace.start()
    try:
        server.start()
        if mode == "desktop-backend":
            _print(f"规划台已启动 http://127.0.0.1:{config.web_port}/workspace")
            _wait()
        else:
            env = {**os.environ, "PAPER_WHIP_WEB_PORT": str(config.web_port),
                   "PAPER_WHIP_REPORTS_DIR": str(services.reports.directory)}
            if services.plan is None:
                env.setdefault("PAPER_WHIP_SHOW_WORKSPACE", "1")
            with subprocess.Popen([str(executable)], cwd=PROJECT, env=env) as desktop:
                try:
                    if desktop.wait() != 0:
                        raise RuntimeError("Paper Whip 桌面窗口启动失败")
                finally:
                    if desktop.poll() is None:
                        desktop.terminate()
    finally:
        try:
            server.stop()
        finally:
            workspace.stop()


def main(argv=None):
    args = _arg_parser().parse_args(argv)
    path = args.config.expanduser().resolve()
    try:
        if args.command == "init":
            return _init(path, args)
        workspace_mode = args.command in {"desktop", "desktop-backend", "tray"}
        if workspace_mode or args.command in {"doctor", "check-aw"}:
            config = load_settings(path, allow_missing=True)
        else:
            if not path.is_file():
                raise ValueError(f"未找到 {path}，请先运行 paper-whip init --paper-dir <论文目录>")
            config = load_settings(path)
        if not workspace_mode and config.tracked_path:
            config = document_settings(config, PlanStore(config.data_dir).read(paper_key(config)))
        activity = Activity(config)
        if args.command == "check-aw":
            result = activity.check()
            _json(result)
            return 0 if result["available"] and result["afk_available"] else 1
        tools = {name: shutil.which(name) for name in ("git", "pandoc")}
        model = LanguageModel(config)
        if args.command == "doctor":
            _json({"python": sys.version.split()[0], "tools": tools, "config": str(path) if path.is_file() else None,
                   "paper_dir": str(config.paper_dir), "paper_exists": config.paper_dir.is_dir(),
                   "paper_file": str(config.paper_file) if config.paper_file else None,
                   "activitywatch": activity.check(), "cloud_configured": model.enabled,
                   "webhook_configured": bool(config.webhook_kind and config.webhook_url)})
            return 0 if all(tools.values()) and path.is_file() and config.paper_dir.is_dir() else 1
        _configure_logging(config)
        if not all(tools.values()):
            raise ValueError("请先安装 Git 和 Pandoc 并加入 PATH")
        if workspace_mode:
            collector = None
            if getattr(args, "start_activitywatch", False):
                from .desktop_startup import paper_whip_running, start_activitywatch

                if paper_whip_running(config.web_port):
                    return 0
                collector = start_activitywatch(config.aw_url)
            try:
                _run_workspace(path, config, args.command)
            finally:
                if collector is not None:
                    collector.close()
            return 0
        if not config.paper_dir.is_dir():
            raise ValueError(f"论文目录不存在：{config.paper_dir}")
        tracker = Tracker(config)
        today = datetime.now(config.tz).date()
        if args.command == "snapshot":
            changed = tracker.scan()
            _json({"new_snapshots": changed, "data_dir": str(config.data_dir), "stats": tracker.day(today, include_diff=False)["current"]})
            return 0
        if args.command == "stats":
            _json(tracker.day(args.date or today, include_diff=False))
            return 0
        reports = Reports(config, tracker, activity, model)
        if args.command in {"report", "web"}:
            document = config.document_data_dir.name if config.tracked_path else "legacy"
            reports.supervision = Supervision(config.data_dir / "runtime.sqlite3", document)
        if args.command == "report":
            if args.push and not (config.webhook_kind and config.webhook_url):
                raise ValueError("请配置 webhook_kind 和 WEBHOOK_URL 后再使用 --push")
            if args.date in (None, today):
                tracker.scan()
            destination = reports.generate(args.date or today, force=True, use_ai=not args.no_ai, push=args.push)
            _print(f"日报已保存 {destination}")
            return 0
        if args.command == "web":
            from .web import WebServer

            WebServer(config, tracker, reports).serve()
            return 0
        runtime = Runtime(config, tracker, activity, reports, model)
        if args.command == "watch":
            runtime.start()
            try:
                runtime.set_supervision(True)
                _print("写作监督已开启。按 Ctrl+C 退出。")
                _wait()
            finally:
                runtime.stop()
        return 0
    except KeyboardInterrupt:
        return 0
    except ValidationError as error:
        for item in error.errors(include_input=False, include_context=False, include_url=False):
            _print(f"配置无效 {'.'.join(map(str, item['loc']))} {item['msg']}", error=True)
        return 1
    except (OSError, ValueError, RuntimeError, sqlite3.Error, yaml.YAMLError) as error:
        _print(str(error), error=True)
        if sys.stderr is None:
            log.error("%s", error)
        return 1
