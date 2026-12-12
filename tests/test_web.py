from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient

from paper_whip import web
from paper_whip.web import WebServer, create_app


class DashboardTracker:
    def history(self, start, end):
        sections = [
            {"name": "实验", "path": "方法 / 实验", "document": "论文.docx", "level": 2, "total": 75},
            {"name": "讨论", "path": "结果 / 讨论", "document": "论文.docx", "level": 2, "total": 25},
            {"name": "附录", "path": "附录", "document": "论文.docx", "level": 1, "total": 20},
        ]
        stats = {
            "total": 120, "chinese": 100, "english": 20,
            "tables": 1, "images": 2, "equations": 3, "sections": sections,
        }
        return [
            {
                "date": (start + timedelta(days=offset)).isoformat(),
                "current": stats,
                "previous": {"total": 100},
                "last_snapshot": end.isoformat() + "T14:20:00+00:00",
                "assets_added": ["图.svg"],
                "diff": "local manuscript content",
            }
            for offset in range((end - start).days + 1)
        ]


class DashboardReports:
    def list_dates(self):
        return ["2026-12-09"]

    def read(self, day):
        if day.isoformat() == "2026-12-09":
            return "# 写作日报\n\n<script>alert('raw')</script>\n\n[bad](javascript:alert())\n\n![remote](https://example.com/image.png)"
        return None


def dashboard_client():
    today = datetime.now(timezone.utc).date()
    config = SimpleNamespace(
        tz=timezone.utc, target_words=500, target_images=4, target_tables=2, deadline=today + timedelta(days=4),
        aw_url="http://127.0.0.1:5600",
        section_targets={"方法 / 实验": 150, "实验": 100, "讨论": 50},
    )
    app = create_app(config, DashboardTracker(), DashboardReports())
    return TestClient(app, base_url="http://127.0.0.1:8765")


def test_local_dashboard_has_stats_and_bundled_assets():
    with dashboard_client() as client:
        assert client.get("/").status_code == 200
        assert client.get("/static/chart.umd.min.js").status_code == 200
        dashboard = client.get("/api/dashboard")
        assert dashboard.status_code == 200
        data = dashboard.json()
        assert len(data["trend"]) == 14
        assert data["goal"]["delta"] == 20
        assert data["goal"]["daily_goal"] == 80
        assert data["goal"]["days_to_deadline"] == 4
        assert data["production"]["metrics"]["images"]["overall"] == 0.5
        assert data["production"]["metrics"]["tables"]["overall"] == 0.5
        assert [(section["name"], section["target"]) for section in data["stats"]["sections"]] == [
            ("实验", 150), ("讨论", 50), ("附录", None),
        ]
        assert data["aw_timeline"] == "http://127.0.0.1:5600/#/timeline"
        assert "local manuscript content" not in dashboard.text
        assert dashboard.headers["cache-control"] == "no-store"


def test_reports_escape_html_and_dashboard_rejects_external_host():
    with dashboard_client() as client:
        assert client.get("/api/dashboard", headers={"host": "external.example"}).status_code == 400
        assert client.get("/api/reports/invalid-date").status_code == 422
        assert client.get("/api/reports/2026-12-08").status_code == 404
        report = client.get("/api/reports/2026-12-09")
        assert report.status_code == 200
        assert "<h1>写作日报</h1>" in report.text
        assert "&lt;script&gt;" in report.text
        assert "<script>" not in report.text
        assert 'href="javascript:' not in report.text
        assert "<img" not in report.text
        assert "frame-ancestors 'none'" in report.headers["content-security-policy"]


def test_tray_web_server_can_start_without_console_streams(monkeypatch):
    from socket import create_server

    with create_server(("127.0.0.1", 0)) as port_probe:
        port = port_probe.getsockname()[1]
    config = SimpleNamespace(web_port=port)
    with monkeypatch.context() as no_console:
        no_console.setattr("sys.stdout", None)
        no_console.setattr("sys.stderr", None)
        server = WebServer(config, DashboardTracker(), DashboardReports())
        try:
            server.start()
            started = server.server.started
        finally:
            server.stop()
    assert started
    assert not server.thread.is_alive()


def test_autostart_setting_uses_workspace_config_and_requires_local_origin(tmp_path, monkeypatch):
    config_path = tmp_path / "paper settings.yaml"
    active = False
    changes = []

    def autostart(path, enabled=None):
        nonlocal active
        assert path == config_path
        if enabled is not None:
            changes.append(enabled)
            active = enabled
        return {"supported": True, "enabled": active}

    monkeypatch.setattr(web, "autostart_status", autostart)
    app = create_app(SimpleNamespace(web_port=8765), DashboardTracker(), DashboardReports(),
                     workspace=SimpleNamespace(path=config_path))
    origin = "http://127.0.0.1:8765"
    url = "/api/settings/autostart"
    headers = {"Origin": origin}
    with TestClient(app, base_url=origin) as client:
        assert client.get(url).json() == {"supported": True, "enabled": False}
        assert client.post(url, json={"enabled": True}).status_code == 403
        assert client.post(url, json={"enabled": True}, headers={"Origin": "https://outside.example"}).status_code == 403
        assert client.post(url, json={"enabled": "true"}, headers=headers).status_code == 422
        assert client.post(url, json={"enabled": True, "path": "override"}, headers=headers).status_code == 422
        assert client.post(url, json={"enabled": True}, headers=headers).json() == {"supported": True, "enabled": True}
        assert client.get(url).json() == {"supported": True, "enabled": True}
        assert client.post(url, json={"enabled": False}, headers=headers).json() == {"supported": True, "enabled": False}
        assert changes == [True, False]
