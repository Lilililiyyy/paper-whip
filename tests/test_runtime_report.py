import json
from base64 import b64decode
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from threading import Thread

from docx import Document
from fastapi.testclient import TestClient
import pytest

from paper_whip.activity_categories import ActivityCategory, DEFAULT_CATEGORIES, SYSTEM_CATEGORIES
from paper_whip.config import Settings
from paper_whip.docx_tracker import Tracker
from paper_whip.llm import LanguageModel
from paper_whip.report import Reports
from paper_whip.runtime import Runtime
from paper_whip.web import create_app
from paper_whip.workspace import Workspace


def settings(tmp_path, **kwargs):
    paper = tmp_path / "paper"
    paper.mkdir()
    return Settings(paper_dir=paper, data_dir=tmp_path / "data", reports_dir=tmp_path / "reports", **kwargs)


class ActivitySample:
    categories = DEFAULT_CATEGORIES + SYSTEM_CATEGORIES

    def __init__(self, began=None):
        self.began = began
        self.category = "slacking"
        self.context = {}

    def role(self, category):
        return next((group.role for group in self.categories if group.id == category), "neutral")

    def get(self, start, end):
        began = max(start, self.began or end - timedelta(minutes=10))
        seconds = (end - began).total_seconds()
        entry = {"category": self.category, "title": "SECRET 窗口", "app": "browser.exe", "seconds": seconds}
        spans = [{**entry, **self.context, "start": began.isoformat(), "end": end.isoformat()}] if seconds > 0 else []
        return {"available": True, "browser_available": True, "seconds": {self.category: max(0, seconds)}, "entries": [entry], "spans": spans}


def test_report_uses_renamed_groups_and_custom_distraction_role(tmp_path, monkeypatch):
    config = settings(tmp_path)
    afternoon = datetime(2026, 12, 9, 14, tzinfo=config.tz)
    activity = ActivitySample()
    activity.categories = (*activity.categories, ActivityCategory(id="break", name="游戏休息", role="distraction", color="#ffcc00"))
    monkeypatch.setattr(activity, "get", lambda start, end: {
        "available": True, "seconds": {"office": 300, "break": 22}, "entries": [], "spans": [
            {"category": "break", "inferred": True, "start": (end - timedelta(seconds=90)).isoformat(),
             "end": (end - timedelta(seconds=75)).isoformat()},
            {"category": "break", "start": (end - timedelta(seconds=7)).isoformat(), "end": end.isoformat()},
        ],
    })
    reports = Reports(config, Tracker(config), activity, LanguageModel(config))
    result = reports.generate(afternoon.date(), now=afternoon, use_ai=False).read_text(encoding="utf-8")
    assert "办公 5.0 分钟（93%）" in result
    assert "游戏休息 0.4 分钟（7%）" in result
    assert "最长分心时段 13:59–14:00" in result


def test_windows_report_workflow_and_cloud_privacy(tmp_path):
    requests = []
    hook_attempts = 0

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            nonlocal hook_attempts
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, body))
            if self.path == "/v1/chat/completions":
                review = {"mentor": "整理今天改过的段落。", "tomorrow": "先给第二段写一句主旨句。", "research_ids": [1, True, 1, 999]}
                response = {"choices": [{"message": {"content": json.dumps(review, ensure_ascii=False)}}]}
            else:
                hook_attempts += 1
                response = {"errcode": 4 if hook_attempts == 1 else 0}
            result = json.dumps(response).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(result)))
            self.end_headers()
            self.wfile.write(result)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}"
            config = settings(tmp_path, llm_api_key="test-key", llm_base_url=f"{base}/v1", llm_model="test-model",
                              webhook_kind="wecom", webhook_url=f"{base}/hook", privacy_mode="diff",
                              redact_keywords=["SECRET"], share_activity_titles=True,
                              target_words=90, target_tables=2, deadline=date(2026, 8, 12))
            today = datetime(2026, 8, 10, 22, 30, tzinfo=config.tz)
            tracker = Tracker(config)
            source = config.paper_dir / "原稿.docx"
            document = Document()
            document.add_heading("SECRET 试验", 1)
            document.add_paragraph("基线段落")
            document.save(source)
            tracker.scan(now=today - timedelta(hours=2))
            document.add_paragraph("SECRET 正文新增 alpha beta")
            document.add_table(rows=1, cols=1)
            document.save(source)
            tracker.scan(now=today - timedelta(hours=1))
            reports = Reports(config, tracker, ActivitySample(), LanguageModel(config))

            with pytest.raises(RuntimeError, match="Webhook"):
                reports.generate(today.date(), now=today, push=True)
            path = reports.generate(today.date(), now=today + timedelta(minutes=1), push=True)
            assert [url for url, _ in requests] == ["/v1/chat/completions", "/hook", "/hook"]
            sent_model = requests[0][1]["messages"][-1]["content"]
            assert "正文新增" in sent_model and "[已脱敏]" in sent_model
            assert "SECRET" not in sent_model and "原稿.docx" not in sent_model
            assert "先给第二段写一句主旨句" in path.read_text(encoding="utf-8")
            assert "摸鱼 10.0 分钟" in path.read_text(encoding="utf-8")
            assert "AI 建议复核" in path.read_text(encoding="utf-8")
            assert "表格累计 1 / 2 个，今日净增 +1" in path.read_text(encoding="utf-8")
            assert "今日综合进度" in path.read_text(encoding="utf-8")
            assert "综合进度" in sent_model
            assert "SECRET" not in requests[1][1]["markdown"]["content"]

            tomorrow = today + timedelta(hours=5)
            reports.generate(today.date(), now=tomorrow, push=True, use_ai=False)
            assert len(requests) == 3

            private = config.model_copy(update={"privacy_mode": "metadata_only", "share_activity_titles": False})
            reports = Reports(private, tracker, ActivitySample(), LanguageModel(private))
            reports.generate(today.date(), force=True, now=tomorrow)
            sent_model = requests[3][1]["messages"][-1]["content"]
            assert all(value not in sent_model for value in ("正文新增", "试验", "窗口", "SECRET", "原稿.docx"))
        finally:
            server.shutdown()
            thread.join(timeout=3)


@pytest.mark.parametrize(("review", "used_text"), [
    ({"error": "unexpected response"}, None),
    ({"mentor": " ", "tomorrow": "", "findings": [None, "  "], "research_ids": [True, 999]}, None),
    ({"mentor": "检查图注是否完整。"}, "检查图注是否完整。"),
    ({"tomorrow": "先补上表格单位。"}, "先补上表格单位。"),
    ({"findings": ["今天修改了方法部分。"]}, "今天修改了方法部分。"),
    ({"research_ids": [1]}, "AI 建议复核"),
])
def test_report_footer_reflects_model_content_used(tmp_path, monkeypatch, review, used_text):
    config = settings(tmp_path, llm_api_key="sample-key", llm_model="sample", share_activity_titles=True)
    model = LanguageModel(config)
    monkeypatch.setattr(model, "review", lambda payload: review)
    reports = Reports(config, Tracker(config), ActivitySample(), model)
    now = datetime(2026, 8, 10, 20, tzinfo=config.tz)
    text = reports.generate(now.date(), now=now).read_text(encoding="utf-8")
    if used_text is not None:
        assert used_text in text
    assert text.rstrip().endswith("· 云端辅助复盘" if used_text else "· 本地规则复盘")


def test_default_privacy_excludes_text_from_model_and_cached_report_push(tmp_path, monkeypatch):
    config = settings(tmp_path, llm_api_key="sample-key", llm_model="sample")
    tracker = Tracker(config)
    now = datetime(2026, 8, 10, 20, tzinfo=config.tz)
    source = config.paper_dir / "真实姓名.docx"
    document = Document()
    document.add_heading("待发表标题", 1)
    document.save(source)
    tracker.scan(now=now - timedelta(hours=2))
    document.add_paragraph("未公开内容")
    document.save(source)
    tracker.scan(now=now - timedelta(hours=1))
    model = LanguageModel(config)
    prompts, pushes = [], []
    monkeypatch.setattr(model, "review", lambda payload: prompts.append(payload) or {})
    monkeypatch.setattr("paper_whip.report.push_report", lambda _cfg, _day, text: pushes.append(text))
    reports = Reports(config, tracker, ActivitySample(), model)
    path = reports.generate(now.date(), now=now)
    assert "待发表标题" in path.read_text(encoding="utf-8")
    reports.generate(now.date(), now=now, push=True)
    assert len(prompts) == len(pushes) == 1
    assert prompts[0]["变化章节"][0]["章节"] == "章节 1"
    assert "净差异摘录" not in prompts[0] and "待确认活动" not in prompts[0]
    assert "今日净增" in pushes[0]
    for value in ("真实姓名", "待发表标题", "未公开内容", "SECRET"):
        assert value not in str(prompts) and value not in pushes[0]


def test_reminders_during_supervision_at_any_hour_and_word_save(tmp_path):
    config = settings(tmp_path, target_words=100, deadline=date(2026, 8, 20))
    start = datetime(2026, 8, 10, 2, 0, tzinfo=config.tz)
    activity = ActivitySample(start)
    tracker = Tracker(config)
    todos = []
    model = LanguageModel(config)
    reports = Reports(config, tracker, activity, model)
    runtime = Runtime(config, tracker, activity, reports, model, notify=lambda title, body: todos.append((title, body)))
    runtime.poll(start)
    assert not runtime.status()["supervision_enabled"] and not todos
    runtime.set_supervision(True, now=start)
    runtime.poll(start + timedelta(minutes=4))
    runtime.poll(start + timedelta(minutes=5))
    runtime.poll(start + timedelta(minutes=6))
    runtime.poll(start + timedelta(minutes=15))
    assert [title for title, _ in todos] == ["回到论文", "论文写作提醒"]
    assert runtime.status()["alert"]["severity"] == "strong"
    runtime.set_supervision(False, now=start + timedelta(minutes=16))
    runtime.poll(start + timedelta(minutes=60))
    assert len(todos) == 2
    runtime.set_supervision(True, now=start + timedelta(minutes=61))
    activity.category = "writing"
    activity.began = start + timedelta(minutes=62)
    runtime.poll(start + timedelta(minutes=106))
    assert len(todos) == 2
    runtime.poll(start + timedelta(minutes=107))
    assert todos[-1][0] == "保存论文"
    runtime.poll(start + timedelta(hours=14))
    assert len(todos) == 3


def test_short_activity_heartbeats_preserve_reminder_streak(tmp_path):
    config = settings(tmp_path)
    start = datetime(2026, 8, 10, 10, 0, tzinfo=config.tz)

    def span(first, last, category, gap=None):
        return {"start": (start + timedelta(seconds=first)).isoformat(),
                "end": (start + timedelta(seconds=last)).isoformat(),
                "category": category, "telemetry_gap": gap}

    spans = [span(0, 150, "slacking"), span(150, 151, "unknown", "missing-window"),
             span(151, 305, "slacking"), span(305, 309, "unknown", "same-window")]
    category, began, end, _ = Runtime._last_run(spans, start + timedelta(seconds=310))
    assert category == "slacking" and began == start and (end - began).total_seconds() == 305
    spans[1] = span(150, 151, "afk")
    _, began, end, _ = Runtime._last_run(spans, start + timedelta(seconds=310))
    assert (end - began).total_seconds() == 154


def test_custom_distraction_role_and_messaging_grace(tmp_path):
    config = settings(tmp_path)
    start = datetime(2026, 8, 10, 10, tzinfo=config.tz)
    activity = ActivitySample(start)
    activity.categories = (*activity.categories, ActivityCategory(id="social", name="聊天", role="distraction", color="#ffcc00"))
    activity.category = "social"
    activity.context = {"app": "wechat.exe", "reminder_grace_seconds": 300}
    tracker = Tracker(config)
    model = LanguageModel(config)
    reports = Reports(config, tracker, activity, model)
    recorded = []
    runtime = Runtime(config, tracker, activity, reports, model, notify=lambda title, body: recorded.append(title))
    runtime.set_supervision(True, now=start)
    runtime.poll(start + timedelta(minutes=5))
    assert runtime.status()["category"] == "social"
    assert not recorded
    runtime.poll(start + timedelta(seconds=301))
    assert recorded == ["回到论文"]


def test_inferred_gaps_do_not_trigger_distraction_alerts(tmp_path):
    config = settings(tmp_path, light_minutes=5)
    tracker = Tracker(config)
    model = LanguageModel(config)
    recorded = []
    start = datetime(2026, 8, 10, 10, 0, tzinfo=config.tz)

    class BridgedActivity(ActivitySample):
        def get(self, _start, end):
            span_base = {"category": "slacking", "title": "Local fixture", "app": "browser.exe"}
            gap_start = start + timedelta(seconds=280)
            gap_end = start + timedelta(seconds=290)
            spans = [{**span_base, "start": start.isoformat(), "end": gap_start.isoformat()},
                     {**span_base, "start": gap_start.isoformat(), "end": min(gap_end, end).isoformat(),
                      "telemetry_gap": "missing-window", "inferred": True}]
            if end > gap_end:
                spans.append({**span_base, "start": gap_end.isoformat(), "end": end.isoformat()})
            return {"available": True, "browser_available": False, "spans": spans}

    activity = BridgedActivity()
    reports = Reports(config, tracker, activity, model)
    runtime = Runtime(config, tracker, activity, reports, model, notify=lambda title, body: recorded.append(title))
    runtime.set_supervision(True, now=start)
    runtime.poll(start + timedelta(seconds=289))
    assert runtime.status()["category"] == "unknown"
    runtime.poll(start + timedelta(seconds=305))
    assert not recorded
    runtime.poll(start + timedelta(seconds=310))
    assert recorded == ["回到论文"]


def test_summary_exports_as_of_request_and_keeps_supervision_enabled(tmp_path, monkeypatch):
    target = tmp_path / "thesis.docx"
    config = Settings(paper_file=target, data_dir=tmp_path / "data", reports_dir=tmp_path / "reports",
                      target_words=40, target_images=2, target_tables=2)
    now = datetime.now(config.tz).replace(hour=13, minute=0, second=0, microsecond=0)
    config.deadline = now.date() + timedelta(days=1)
    clock = [now - timedelta(seconds=8)]
    monkeypatch.setattr(Runtime, "_now", lambda self: clock[0])
    workspace = Workspace(tmp_path / "config.yaml", config)
    workspace.running = True
    services = workspace.active()
    document = Document()
    document.add_heading("Methods", 1)
    document.add_paragraph("Starting text")
    document.save(target)
    services.tracker.scan(now=now - timedelta(minutes=5))
    document.add_paragraph("A new study")
    document.add_table(rows=1, cols=1)
    document.add_picture(BytesIO(b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAACklEQVR42mNgAAAAAgABSK+kcQAAAABJRU5ErkJggg==")))
    document.save(target)
    services.tracker.scan(now=now - timedelta(seconds=2))
    monkeypatch.setattr(services.activity, "get", lambda *args, **kwargs: {
        "available": True, "browser_available": False, "seconds": {}, "entries": [], "spans": [],
    })

    app = create_app(config, services.tracker, services.reports, workspace=workspace)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        headers = {"Origin": "http://127.0.0.1"}
        assert not services.runtime.status()["supervision_enabled"]
        assert client.post("/api/control/supervision", headers=headers, json={"enabled": True}).raise_for_status().json()["ok"]
        clock[0] = now
        assert client.post("/api/control/summary", headers=headers).raise_for_status().json()["ok"]
        status = services.runtime.status()
        assert status["supervision_enabled"] and status["summary_state"] == "pending"
        assert services.reports.list_dates() == []

        restarted = Runtime(services.config, services.tracker, services.activity, services.reports, services.model)
        assert restarted.status()["summary_state"] == "pending"
        services.runtime = restarted
        request = restarted._pending_summary(now)
        restarted.request_report(now=now)
        assert request == now and restarted._pending_summary(now) == request
        clock[0] = now + timedelta(seconds=3)
        document.add_paragraph("Saved after request")
        document.save(target)
        services.tracker.scan(now=clock[0])
        restarted._generate_summary(request)
        assert restarted.status()["summary_state"] == "ready"
        assert restarted.status()["supervision_enabled"]
        assert restarted._pending_summary(now) is None

        history = client.get("/api/progress/history?days=2").raise_for_status().json()["days"]
        assert [day["date"] for day in history] == [(now.date() - timedelta(days=1)).isoformat(), now.date().isoformat()]
        assert (history[-1]["words"], history[-1]["images"], history[-1]["tables"]) == (6, 1, 1)
        dashboard = client.get("/api/dashboard").raise_for_status().json()
        assert dashboard["production"]["metrics"]["images"]["current"] == 1
        assert dashboard["production"]["metrics"]["tables"]["current"] == 1
        archived = client.get(f"/api/reports/{now.date()}").raise_for_status().text
        assert "图片" in archived and "表格" in archived and "+3" in archived

        assert client.post("/api/control/supervision", headers=headers, json={"enabled": False}).is_success
        assert not restarted.status()["supervision_enabled"]
