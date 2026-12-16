from datetime import datetime, timedelta
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

from paper_whip import desktop_startup
from paper_whip.coach import BUILTIN, Presentation, feedback, research_rule
from paper_whip.config import Settings
from paper_whip.web import create_app
from paper_whip.workspace import Workspace, paper_key


@pytest.fixture
def coach(tmp_path):
    from shutil import copyfile
    paper = tmp_path / "隐私稿件.docx"
    copyfile(Path(__file__).parents[1] / "docs/example/paper-whip-demo.docx", paper)
    config = Settings(paper_file=paper, data_dir=tmp_path / "data", reports_dir=tmp_path / "reports")
    ws = Workspace(tmp_path / "config.yaml", config)
    current = ws.active()
    current.tracker.scan()
    app = create_app(config, current.tracker, current.reports, current.runtime, workspace=ws)
    with TestClient(app, base_url="http://127.0.0.1",
                    headers={"Origin": "http://127.0.0.1", "X-Paper-Whip-Document": paper_key(config)}) as client:
        yield ws, client


def test_local_voice_changes_and_scoped_corrections(tmp_path):
    for persona, phrases in BUILTIN.items():
        cfg = Settings(paper_dir=tmp_path, data_dir=tmp_path / "data", persona=persona)
        for kind in ("light", "strong", "word", "progress", "rest"):
            first = getattr(phrases, kind)[0]
            message, phrase = feedback(cfg, kind, {"delta": 3, "shortfall": 80}, 15, previous=first)
            assert phrase != first and phrase in getattr(phrases, kind)
            if kind == "strong":
                assert "15 分钟" in message and "80 字" in message
    assert research_rule(cfg, {"app": "chrome.exe", "title": "Google Chrome"}) is None
    assert research_rule(cfg, {"inferred": True, "app": "steam"}) is None
    assert research_rule(cfg, {"title": "", "app": "steam.exe"}).kind == "app"


def test_alert_correction_and_recording_mode(coach, monkeypatch):
    ws, client = coach
    service = ws.active()
    reminders = []
    service.runtime.notify = lambda *args: reminders.append(args)
    start = datetime.now(ws.base.tz) - timedelta(minutes=18)

    def activity(begin, end, **_):
        return {"available": True, "browser_available": True, "seconds": {"slacking": 300}, "spans": [
            {"start": begin.isoformat(), "end": end.isoformat(), "category": "slacking",
             "title": "SECRET 课程视频 - Google Chrome", "domain": "bilibili.com", "app": "chrome.exe"}]}

    monkeypatch.setattr(service.activity, "get", activity)
    service.runtime.set_supervision(True, now=start)
    assert client.put("/api/phrases", json={"strong": ["SECRET 自定义提醒"]}).is_success
    display = {"privacy": True, "quiet": True, "sound": "tap"}
    assert client.put("/api/presentation", json=display).json() == display
    assert Presentation.load(ws.base.data_dir).privacy
    service.runtime.poll(start + timedelta(minutes=17))
    alert = service.runtime.status()["alert"]
    assert alert["can_correct"] and not reminders and "SECRET" not in str(alert)
    assert client.post("/api/coach/research", json={"id": "stale"}).status_code == 422
    assert client.post("/api/coach/research", headers={"X-Paper-Whip-Document": "other"},
                       json={"id": alert["id"]}).status_code == 409
    response = client.post("/api/coach/research", json={"id": alert["id"]})
    assert response.is_success and "SECRET" not in response.text
    rule = ws.base.activity_rules[0]
    assert rule.kind == "title" and rule.scope.value == "bilibili.com"
    assert client.post("/api/activity/rules/undo", json={"token": response.json()["undo_token"]}).is_success
    assert not ws.base.activity_rules


def test_sprint_supervised_ratio_and_card_whitelist(coach, monkeypatch):
    ws, client = coach
    services = ws.active()
    now = datetime.now(ws.base.tz)
    payload = {"started": (now - timedelta(minutes=25)).isoformat(), "ended": now.isoformat(), "baseline": 100}
    result = client.post("/api/coach/sprint", json=payload).json()
    assert result["words"] == 180 and result["focus"] is None
    monkeypatch.setattr(services.runtime.supervision, "intervals", lambda a, b: [(a, b)])
    monkeypatch.setattr(services.activity, "get", lambda *a, **kw: {
        "available": True, "seconds": {"writing": 120, "office": 60, "slacking": 60, "unknown": 80, "afk": 100}})
    assert client.post("/api/coach/sprint", json=payload).json()["focus"] == .75
    assert client.post("/api/coach/sprint", json={**payload, "started": "2022-01-01T00:00:00Z"}).status_code == 422
    assert client.put("/api/phrases", json={"progress": ["SECRET"], "rest": ["SECRET"]}).is_success
    assert client.get("/api/phrases").json()["custom"]["rest"] == ["SECRET"]
    assert client.put("/api/phrases", json={"rest": ["a" * 81]}).status_code == 422
    assert client.put("/api/phrases", json={"path": "outside"}).status_code == 422
    history = client.get("/api/progress/history")
    assert "SECRET" not in history.text and "隐私稿件" not in history.text
    assert len(history.json()["days"]) == 91


@pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop")
def test_private_job_lifecycle_without_collecting(monkeypatch, tmp_path):
    # Use an inert system console utility instead of ever launching a real collector.
    import os
    job = desktop_startup._start_private_collector(Path(os.environ["SystemRoot"]) / "System32/hostname.exe")
    job.close()
    monkeypatch.setattr(desktop_startup, "PROJECT", tmp_path)
    path = tmp_path / "vendor/activitywatch/aw-qt.exe"
    path.parent.mkdir(parents=True)
    path.touch()
    assert desktop_startup._activitywatch_executable() == path
    monkeypatch.setattr(desktop_startup, "_local_status", lambda _: {})
    monkeypatch.setattr(desktop_startup, "_activitywatch_process_exists", lambda: False)
    monkeypatch.setattr(desktop_startup, "_start_private_collector", lambda exe: job)
    assert desktop_startup.start_activitywatch("http://127.0.0.1:5600") is job
    monkeypatch.setattr(desktop_startup, "_activitywatch_process_exists", lambda: True)
    assert desktop_startup.start_activitywatch("http://127.0.0.1:5600") is None
