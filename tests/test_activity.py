from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from paper_whip.activity import Activity
from paper_whip.activity_categories import DEFAULT_CATEGORIES
from paper_whip.activity_rules import ActivityRule, RESEARCH_PATTERNS, SLACK_PATTERNS
from paper_whip.config import Settings


BASE = datetime(2026, 12, 9, 1, tzinfo=timezone.utc)
HOST = "paper-host"
WINDOW = f"aw-watcher-window_{HOST}"
AFK = f"aw-watcher-afk_{HOST}"
EDGE = f"aw-watcher-web-edge_{HOST}"
CHROME = "aw-watcher-web-chrome"


def event(minute, duration, **data):
    return {"timestamp": (BASE + timedelta(minutes=minute)).isoformat(),
            "duration": duration, "data": data}


def bucket(kind, host=HOST):
    return {"type": kind, "hostname": host}


def server(buckets, data):
    def handler(request):
        assert request.method == "GET"
        if request.url.path == "/api/0/buckets/":
            return httpx.Response(200, json=buckets)
        if request.url.path == "/api/0/info":
            return httpx.Response(200, json={"hostname": HOST})
        prefix, key, suffix = request.url.path.removeprefix("/api/0/").split("/")
        assert (prefix, suffix) == ("buckets", "events")
        assert datetime.fromisoformat(request.url.params["start"]).utcoffset() == timedelta()
        assert datetime.fromisoformat(request.url.params["end"]).utcoffset() == timedelta()
        if key not in data:
            return httpx.Response(404)
        return httpx.Response(200, json=data[key])

    return httpx.MockTransport(handler)


def test_browser_intersects_window_and_afk_and_only_tracked_word_counts(tmp_path, monkeypatch):
    (tmp_path / "论文 - 实验.docx").touch()
    monkeypatch.setattr("paper_whip.activity.gethostname", lambda: "another local name")
    remote = "aw-watcher-web-edge_other-host"
    buckets = {WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus"),
               EDGE: bucket("web.tab.current"), CHROME: bucket("web.tab.current", "unknown"),
               remote: bucket("web.tab.current", "other-host"),
               "aw-watcher-window_other": bucket("currentwindow", "other-host")}
    activity = Activity(Settings(paper_dir=tmp_path), transport=server(buckets, {
        WINDOW: [event(4, 60, app="WINWORD.EXE", title="其他稿件 - Word"),
                 event(3, 60, app="chrome.exe", title="Word 论文排版教程 - Google Chrome"),
                 event(2, 60, app="chrome.exe", title="看番 - Google Chrome"),
                 event(1, 60, app="msedge.exe", title="文献搜索 - Microsoft Edge"),
                 event(0, 60, app=r"C:\Program Files\WINWORD.EXE", title="论文 - 实验.docx [只读] - Word")],
        AFK: [event(0, 300, status="not-afk"), event(0.5, 30, status="afk")],
        EDGE: [event(1, 60, title="文献搜索", url="https://www.cnki.net/search?q=private")],
        CHROME: [event(1, 120, title="看番", url="https://www.bilibili.com/video/secret"),
                 event(3, 60, title="Word 论文排版教程", url="https://www.bilibili.com/video/private")],
        remote: [event(1, 60, title="文献搜索", url="https://www.bilibili.com/video/other")],
    }))

    assert activity.check() == {
        "connected": True, "available": True, "afk_available": True, "browser_available": True, "hostname": HOST,
    }
    zone = ZoneInfo("Asia/Shanghai")
    data = activity.get(BASE.astimezone(zone), (BASE + timedelta(minutes=5)).astimezone(zone))
    assert data["seconds"] == {"writing": 30, "office": 60, "transmission": 0, "development": 0,
                               "browser": 120, "slacking": 60, "afk": 30, "unknown": 0}
    assert [span["category"] for span in data["spans"]] == [
        "writing", "afk", "browser", "slacking", "browser", "office",
    ]
    assert data["spans"][0]["start"] == "2026-12-09T09:00:00+08:00"
    assert "https://" not in str(data)
    assert "private" not in str(data)


def test_no_extension_falls_back_to_window_title_and_strips_raw_urls(tmp_path):
    settings = Settings(paper_dir=tmp_path, aw_hostname=HOST)
    buckets = {WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus")}
    activity = Activity(settings, transport=server(buckets, {
        WINDOW: [event(0, 60, app="msedge.exe", title="https://www.cnki.net/?token=secret"),
                 event(1, 60, app="chrome.exe", title="热门视频 - 哔哩哔哩 - Google Chrome")],
        AFK: [event(0, 120, status="not-afk")],
    }))
    data = activity.get(BASE, BASE + timedelta(minutes=2))
    assert data["available"] and not data["browser_available"]
    assert data["seconds"]["browser"] == data["seconds"]["slacking"] == 60
    assert data["entries"][0]["title"] == "www.cnki.net"


def test_single_document_activity_distinguishes_other_word_files(tmp_path):
    selected = tmp_path / "正稿.docx"
    selected.touch()
    (tmp_path / "旧稿.docx").touch()
    activity_server = server({WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus")}, {
        WINDOW: [event(0, 60, app="WINWORD.EXE", title="正稿 [只读] - Word"),
                 event(1, 60, app="WINWORD.EXE", title="旧稿.docx - Word")],
        AFK: [event(0, 120, status="not-afk")],
    })
    selected_config = Settings(paper_file=selected, aw_hostname=HOST)
    activity = Activity(selected_config, transport=activity_server)
    result = activity.get(BASE, BASE + timedelta(minutes=2))
    assert result["seconds"]["writing"] == result["seconds"]["office"] == 60

    unselected = Settings(paper_dir=tmp_path, single_document_only=True, aw_hostname=HOST)
    activity = Activity(unselected, transport=activity_server)
    assert activity.get(BASE, BASE + timedelta(minutes=2))["seconds"]["writing"] == 0


def test_messaging_counts_as_distraction_immediately_with_reminder_grace(tmp_path):
    settings = Settings(paper_dir=tmp_path, aw_hostname=HOST, message_grace_minutes=5)
    activity = Activity(settings, transport=server({WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus")}, {
        WINDOW: [event(0, 239, app="WeChat.exe", title="导师"),
                 event(4, 180, app="WeChat.exe", title="项目群"),
                 event(7, 60, app="Zotero.exe", title="Zotero"),
                 event(8, 60, app="WeChat.exe", title="导师")],
        AFK: [event(0, 540, status="not-afk")],
    }))
    data = activity.get(BASE + timedelta(minutes=4), BASE + timedelta(minutes=9))
    assert data["seconds"]["office"] == 60
    assert data["seconds"]["slacking"] == 240
    assert [(span["category"], span.get("reminder_grace_seconds")) for span in data["spans"]] == [
        ("slacking", 300), ("office", None), ("slacking", 300),
    ]
    inferred = activity.get(BASE, BASE + timedelta(minutes=9))["spans"][1]
    assert inferred["telemetry_gap"] == "missing-window"
    assert "reminder_grace_seconds" not in inferred


def test_afk_heartbeat_lag_only_tags_the_unchanged_window(tmp_path):
    settings = Settings(paper_dir=tmp_path, aw_hostname=HOST)
    activity = Activity(settings, transport=server({WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus")}, {
        WINDOW: [event(0, 64, app="chrome.exe", title="知乎"),
                 event(64 / 60, 5, app="Zotero.exe", title="Saved papers")],
        AFK: [event(0, 60, status="not-afk")],
    }))
    data = activity.get(BASE, BASE + timedelta(seconds=69))
    assert data["seconds"]["slacking"] == 64
    assert data["seconds"]["unknown"] == 5
    assert data["spans"][1]["telemetry_gap"] == "same-window"
    assert data["spans"][1]["inferred"]
    assert "telemetry_gap" not in data["spans"][2]
    assert not data["spans"][2]["confirmed"]


def test_missing_afk_and_unavailable_server_do_not_trigger_slacking(tmp_path):
    settings = Settings(paper_dir=tmp_path, aw_hostname=HOST)
    activity = Activity(settings, transport=server({WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus")}, {
        WINDOW: [event(0, 60, app="chrome.exe", title="知乎")],
    }))
    data = activity.get(BASE, BASE + timedelta(minutes=1))
    assert data["available"] and not data["afk_available"]
    assert data["seconds"]["slacking"] == 0
    assert data["seconds"]["unknown"] == 60

    def offline(request):
        raise httpx.ConnectError("server unreachable", request=request)

    activity = Activity(settings, transport=httpx.MockTransport(offline))
    assert not activity.check()["connected"]
    data = activity.get(BASE, BASE + timedelta(hours=1))
    assert not data["available"]
    assert data["spans"] == []
    assert sum(data["seconds"].values()) == 0


def test_plain_rules_use_title_then_specific_domain_then_app(tmp_path):
    settings = Settings(paper_dir=tmp_path, aw_hostname=HOST, activity_rules=[
        {"kind": "app", "value": "MSedge.EXE", "category": "slacking"},
        {"kind": "domain", "value": "https://www.example.org/read?token=private", "category": "slacking"},
        {"kind": "domain", "value": "papers.example.org", "category": "research"},
        {"kind": "title", "value": "[视频]", "category": "slacking"},
    ])
    buckets = {WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus"), EDGE: bucket("web.tab.current")}
    windows = ["学术搜索", "学术搜索 [视频]", "别的网站", "无扩展 谷歌学术"]
    activity = Activity(settings, transport=server(buckets, {
        WINDOW: [event(index, 60, app="msedge.exe", title=f"{title} - Microsoft Edge") for index, title in enumerate(windows)],
        AFK: [event(0, 240, status="not-afk")],
        EDGE: [event(0, 60, title=windows[0], url="https://www.papers.example.org/results?token=private"),
               event(1, 60, title=windows[1], url="https://papers.example.org/other"),
               event(2, 60, title=windows[2], url="https://notexample.org/private")],
    }))
    result = activity.get(BASE, BASE + timedelta(minutes=4))
    assert [span["category"] for span in result["spans"]] == ["office", "slacking", "slacking", "slacking"]
    assert settings.activity_rules[1].value == "example.org"
    recent = activity.recent(BASE + timedelta(minutes=4))
    assert [item["domain"] for item in recent["activities"]] == [None, "notexample.org", "papers.example.org", "www.papers.example.org"]
    assert "token" not in str(recent) and "/private" not in str(recent)


def test_duplicate_plain_rules_are_reported_before_settings_are_saved(tmp_path):
    with pytest.raises(ValidationError, match="只能保存一条"):
        Settings(paper_dir=tmp_path, activity_rules=[
            {"kind": "app", "value": "Zotero.exe", "category": "research"},
            {"kind": "app", "value": "ZOTERO", "category": "slacking"},
        ])


def test_recent_window_can_be_classified_without_browser_extension(tmp_path, monkeypatch):
    from paper_whip.config import load_settings
    from paper_whip.web import create_app
    from paper_whip.workspace import Workspace

    now = datetime.now(timezone.utc) - timedelta(minutes=1)
    config_path = tmp_path / "config.yaml"
    settings = Settings(paper_dir=tmp_path, aw_hostname=HOST, data_dir=tmp_path / "state", reports_dir=tmp_path / "reports")
    transport = server({WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus")}, {
        WINDOW: [{"timestamp": now.isoformat(), "duration": 30,
                  "data": {"app": "msedge.exe", "title": "检索论文 [工作窗口] - Microsoft Edge"}}],
        AFK: [{"timestamp": now.isoformat(), "duration": 30, "data": {"status": "not-afk"}}],
    })
    monkeypatch.setattr(Activity, "_client", lambda self: httpx.Client(base_url="http://localhost/api/0/", transport=transport))
    workspace = Workspace(config_path, settings)
    services = workspace.active()
    app = create_app(settings, services.tracker, services.reports, workspace=workspace)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        initial = client.get("/api/activity/recent").raise_for_status().json()
        assert not initial["browser_available"]
        assert initial["activities"][0]["category"] == "browser"
        assert initial["activities"][0]["domain"] is None
        payload = {"activity_rules": [{"kind": "title", "value": "[工作窗口]", "category": "research"}]}
        client.put("/api/settings", headers={"Origin": "http://127.0.0.1"}, json=payload).raise_for_status()
        updated = client.get("/api/activity/recent").raise_for_status().json()
        assert updated["activities"][0]["category"] == "office"
        assert load_settings(config_path).activity_rules[0].value == "[工作窗口]"


def test_daily_activity_splits_one_interval_at_local_midnight(tmp_path):
    zone = ZoneInfo("Asia/Shanghai")
    midnight = datetime(2026, 12, 10, tzinfo=zone)
    marker = ((midnight - timedelta(seconds=30)).astimezone(timezone.utc) - BASE).total_seconds() / 60
    buckets = {WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus")}
    activity = Activity(Settings(paper_dir=tmp_path, aw_hostname=HOST), transport=server(buckets, {
        WINDOW: [event(marker, 60, app="Zotero.exe", title="Local reference collection")],
        AFK: [event(marker, 60, status="not-afk")],
    }))
    result = activity.daily_totals(midnight + timedelta(minutes=1), 3)
    assert result["available"]
    assert [day["date"] for day in result["days"]] == ["2026-12-08", "2026-12-09", "2026-12-10"]
    assert [day["seconds"]["office"] for day in result["days"]] == [0, 30, 30]


def test_builtin_categories_apply_with_saved_patterns_and_user_overrides(tmp_path):
    target = tmp_path / "正稿.docx"
    settings = Settings(paper_file=target, aw_hostname=HOST,
                        research_patterns=[*RESEARCH_PATTERNS, r"V2EX"],
                        slack_patterns=[*SLACK_PATTERNS, r"ActivityWatch", r"独立技术教程"],
                        activity_rules=[{"kind": "app", "value": "WINWORD.EXE", "category": "routine"},
                                        {"kind": "title", "value": "ActivityWatch 文档", "category": "routine"}])
    buckets = {WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus")}
    windows = [("WINWORD.EXE", "正稿.docx - Word"), ("paper-whip-desktop.exe", "Paper Whip · 写作台"),
               ("explorer.exe", "文件夹"), ("Chrome.exe", "GitHub - Google Chrome"),
               ("Chrome.exe", "V2EX - Google Chrome"), ("Chrome.exe", "ActivityWatch 文档 - Google Chrome"),
               ("Chrome.exe", "独立技术教程 · GitHub - Google Chrome"), ("WeChatAppEx.exe", "与朋友聊天"),
               ("WeChatAppEx.exe", "美团外卖"), ("Chrome.exe", "新标签页 - Google Chrome")]
    activity = Activity(settings, transport=server(buckets, {
        WINDOW: [event(index, 60, app=app, title=title) for index, (app, title) in enumerate(windows)],
        AFK: [event(0, 600, status="not-afk")],
    }))

    assert [span["category"] for span in activity.get(BASE, BASE + timedelta(minutes=10))["spans"]] == [
        "writing", "office", "office", "browser", "office",
        "office", "slacking", "slacking", "slacking", "browser",
    ]


def test_bridge_short_switch_and_tail_preserves_long_gaps_and_afk(tmp_path):
    settings = Settings(paper_dir=tmp_path, aw_hostname=HOST)
    buckets = {WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus")}
    activity = Activity(settings, transport=server(buckets, {
        WINDOW: [event(0, 60, app="chrome.exe", title="哔哩哔哩"),
                 event(75 / 60, 20, app="Zotero.exe", title="资料"),
                 event(111 / 60, 29, app="explorer.exe", title="资料文件夹")],
        AFK: [event(0, 147, status="not-afk"), event(2, 7, status="afk")],
    }))
    data = activity.get(BASE, BASE + timedelta(seconds=147))
    assert data["seconds"] == {"writing": 0, "office": 64, "transmission": 0, "development": 0,
                               "browser": 0, "slacking": 60, "afk": 7, "unknown": 16}
    assert [(span["category"], span["telemetry_gap"]) for span in data["spans"] if span.get("inferred")] == [
        ("office", "missing-window"), ("office", "missing-window"),
    ]


def test_unclassified_groups_confirmed_unknown_by_rule_target(tmp_path):
    settings = Settings(paper_dir=tmp_path, aw_hostname=HOST)
    chrome = f"{CHROME}_{HOST}"
    buckets = {WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus"), chrome: bucket("web.tab.current")}
    activity = Activity(settings, transport=server(buckets, {
        WINDOW: [event(0, 60, app="unknownview.exe", title="Local sample"),
                 event(1, 30, app="UnknownView.EXE", title="Other sample"),
                 event(2, 40, app="chrome.exe", title="资料站 A - Google Chrome"),
                 event(3, 20, app="chrome.exe", title="资料站 B - Google Chrome"),
                 event(4, 30, app="chrome.exe", title="讨论 - Google Chrome"),
                 event(5, 40, app="unchecked.exe", title="No AFK evidence")],
        AFK: [event(0, 270, status="not-afk")],
        chrome: [event(2, 40, title="资料站 A", url="https://www.example.org/a?token=secret"),
                 event(3, 20, title="资料站 B", url="https://example.org/b")],
    }))

    now = (BASE + timedelta(minutes=6)).astimezone(settings.tz)
    data = activity.unclassified(now)
    assert data["available"] and data["browser_available"]
    assert [(item["kind"], item["pattern"], item["seconds"]) for item in data["activities"]] == [
        ("app", "unknownview.exe", 90),
    ]
    assert "token" not in str(data)


def test_live_category_tracks_foreground_with_existing_rules_without_querying_history(tmp_path, monkeypatch):
    target = tmp_path / "论文.docx"
    settings = Settings(paper_file=target, activity_rules=[
        {"kind": "title", "value": "审批窗口", "category": "slacking"},
    ])
    windows = iter([
        ("WINWORD.EXE", "论文.docx [只读] - Word"),
        ("explorer.exe", "资料文件夹"),
        ("explorer.exe", "审批窗口"),
    ])
    monkeypatch.setattr("paper_whip.activity._foreground_window", lambda: next(windows))

    def unexpected_client(self):
        pytest.fail("The foreground preview must not query ActivityWatch")

    monkeypatch.setattr(Activity, "_client", unexpected_client)
    activity = Activity(settings)
    assert [activity.live_category(BASE + timedelta(seconds=step)) for step in range(3)] == [
        "writing", "office", "slacking",
    ]


def test_live_category_only_reuses_fresh_browser_domain_for_the_same_window_title(tmp_path, monkeypatch):
    settings = Settings(paper_dir=tmp_path, activity_rules=[
        {"kind": "domain", "value": "library.example", "category": "research"},
    ])
    windows = iter([
        ("chrome.exe", "阅览室 - Google Chrome"),
        ("chrome.exe", "临时窗口 - Google Chrome"),
        ("chrome.exe", "阅览室 - Google Chrome"),
        ("chrome.exe", "https://library.example/page?token=secret - Google Chrome"),
    ])
    monkeypatch.setattr("paper_whip.activity._foreground_window", lambda: next(windows))
    observed = {"app": "chrome.exe", "title": "阅览室", "domain": "library.example",
                "end": BASE.isoformat(), "category": "research"}
    activity = Activity(settings)
    assert activity.live_category(BASE, observed=observed) == "office"
    assert activity.live_category(BASE + timedelta(seconds=1), observed=observed) == "browser"
    assert activity.live_category(BASE + timedelta(minutes=2), observed=observed) == "browser"
    assert activity.live_category(BASE + timedelta(minutes=2)) == "office"


def test_live_category_resumes_after_input_and_shows_messaging_immediately(tmp_path, monkeypatch):
    settings = Settings(paper_dir=tmp_path, message_grace_minutes=0.05)
    activity = Activity(settings)
    monkeypatch.setattr("paper_whip.activity._foreground_window", lambda: ("wechat.exe", "聊天"))
    observed = {"category": "afk", "start": (BASE - timedelta(seconds=60)).isoformat()}
    idle = 180.0
    monkeypatch.setattr("paper_whip.activity._idle_seconds", lambda: idle)
    assert activity.live_category(BASE, observed=observed, afk=True) == "afk"
    idle = 1.0
    assert activity.live_category(BASE + timedelta(seconds=1), observed=observed, afk=True) == "slacking"
    assert activity.live_category(BASE + timedelta(seconds=3)) == "slacking"
    assert activity.live_category(BASE + timedelta(seconds=4)) == "slacking"
    assert activity.live_category(BASE + timedelta(seconds=10)) == "slacking"


def test_live_category_skips_remote_hostname_and_handles_unavailable_foreground(tmp_path, monkeypatch):
    monkeypatch.setattr("paper_whip.activity.gethostname", lambda: "this-device")
    probe_called = []

    def unavailable():
        probe_called.append(True)
        return None

    monkeypatch.setattr("paper_whip.activity._foreground_window", unavailable)
    assert Activity(Settings(paper_dir=tmp_path, aw_hostname="another-device")).live_category(BASE) is None
    assert not probe_called
    assert Activity(Settings(paper_dir=tmp_path)).live_category(BASE) is None
    assert probe_called == [True]


def test_scoped_title_rules_keep_legacy_semantics_and_explain_winner(tmp_path):
    target = tmp_path / "正稿.docx"
    legacy = {"kind": "title", "value": "建模", "category": "slacking"}
    scoped = dict(legacy, category="research", scope={"kind": "domain", "value": "https://www.bilibili.com/video"})
    other = dict(legacy, category="routine", scope={"kind": "app", "value": "View.EXE"})
    disabled_for_writing = {"kind": "app", "value": "WINWORD.EXE", "category": "slacking"}
    settings = Settings(paper_file=target, aw_hostname=HOST, activity_rules=[legacy, scoped, other, disabled_for_writing])
    assert settings.model_dump(mode="json")["activity_rules"][0] == legacy
    assert settings.activity_rules[1].scope.value == "bilibili.com"
    assert settings.activity_rules[2].identity == ("title", "建模", "app", "view")
    with pytest.raises(ValidationError, match="只能保存一条"):
        Settings(paper_file=target, activity_rules=[scoped, dict(scoped, scope={"kind": "domain", "value": "bilibili.com"})])
    with pytest.raises(ValidationError, match="只有窗口标题规则"):
        ActivityRule.model_validate(dict(disabled_for_writing, scope={"kind": "app", "value": "View.exe"}))

    buckets = {WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus"), EDGE: bucket("web.tab.current")}
    activity = Activity(settings, transport=server(buckets, {
        WINDOW: [event(0, 60, app="msedge.exe", title="建模实操 - Microsoft Edge"),
                 event(1, 60, app="msedge.exe", title="建模讨论 - Microsoft Edge"),
                 event(2, 60, app="view.exe", title="建模练习"),
                 event(3, 60, app="WINWORD.EXE", title="正稿.docx - Word")],
        AFK: [event(0, 240, status="not-afk")],
        EDGE: [event(0, 60, title="建模实操", url="https://www.bilibili.com/video?private=xx"),
               event(1, 60, title="建模讨论", url="https://another.example/topic")],
    }))
    rows = activity.review(BASE + timedelta(minutes=4))["activities"]
    assert [row["category"] for row in rows] == ["writing", "office", "slacking", "office"]
    assert rows[0]["source"] == {"kind": "tracked"} and rows[0]["suggested_rule"] is None
    assert rows[2]["source"] == {"kind": "custom", "rule": legacy}
    assert rows[3]["source"]["rule"]["scope"] == {"kind": "domain", "value": "bilibili.com"}
    assert "private" not in str(rows)


def test_review_only_groups_confirmed_intervals_and_preserves_matching_title(tmp_path):
    settings = Settings(paper_dir=tmp_path, aw_hostname=HOST)
    buckets = {WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus")}
    activity = Activity(settings, transport=server(buckets, {
        WINDOW: [event(0, 20, app="chrome.exe", title="方法 | 入门 - Google Chrome"),
                 event(1, 30, app="CHROME.EXE", title="方法 | 入门 - Google Chrome"),
                 event(2, 40, app="chrome.exe", title="Google Chrome"),
                 event(3, 60, app="chrome.exe", title="未确认页面")],
        AFK: [event(0, 160, status="not-afk")],
    }))
    rows = activity.review(BASE + timedelta(minutes=4))["activities"]
    assert [row["seconds"] for row in rows] == [40, 50]
    assert rows[0]["suggested_rule"] is None
    assert rows[1]["source"] == {"kind": "default"}
    rule = ActivityRule(category="research", **rows[1]["suggested_rule"])
    assert rule.value == "方法 | 入门"
    assert activity.preview(BASE + timedelta(minutes=4), [rule], rule)["matched_seconds"] == 50


def test_rule_preview_uses_one_timeline_and_counts_only_actual_effect(tmp_path, monkeypatch):
    settings = Settings(paper_dir=tmp_path, aw_hostname=HOST, activity_rules=[
        {"kind": "domain", "value": "video.example", "category": "slacking"},
    ])
    buckets = {WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus"), EDGE: bucket("web.tab.current")}
    activity = Activity(settings, transport=server(buckets, {
        WINDOW: [event(0, 30, app="msedge.exe", title="有限元建模 - Microsoft Edge"),
                 event(1, 60, app="msedge.exe", title="推荐视频 - Microsoft Edge"),
                 event(2, 20, app="msedge.exe", title="有限元建模 - Microsoft Edge")],
        AFK: [event(0, 140, status="not-afk")],
        EDGE: [event(0, 30, title="有限元建模", url="https://video.example/tutorial"),
               event(1, 60, title="推荐视频", url="https://video.example/recs"),
               event(2, 20, title="有限元建模", url="https://other.example/forum")],
    }))
    calls = []
    read_streams = activity._read_streams

    def count_reads(start, end):
        calls.append(start)
        return read_streams(start, end)

    monkeypatch.setattr(activity, "_read_streams", count_reads)
    rule = ActivityRule(kind="title", value="有限元建模", category="research", scope={"kind": "domain", "value": "video.example"})
    preview = activity.preview(BASE + timedelta(minutes=3), [*settings.activity_rules, rule], rule)
    assert len(calls) == 1
    assert preview["matched_count"] == preview["changed_count"] == 1
    assert preview["matched_seconds"] == preview["changed_seconds"] == 30
    assert preview["examples"] == [{
        "app": "msedge.exe", "title": "有限元建模", "domain": "video.example", "category": "slacking",
        "next_category": "office", "seconds": 30.0, "at": (BASE + timedelta(seconds=30)).isoformat(),
    }]
    assert activity.review(BASE + timedelta(minutes=3))["activities"][-1]["category"] == "slacking"


def test_removing_rule_preview_moves_all_messaging_time_to_distraction(tmp_path):
    settings = Settings(paper_dir=tmp_path, aw_hostname=HOST, message_grace_minutes=0.5, activity_rules=[
        {"kind": "app", "value": "WeChat", "category": "research"},
    ])
    activity = Activity(settings, transport=server({WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus")}, {
        WINDOW: [event(0, 90, app="WeChat.exe", title="聊天")], AFK: [event(0, 90, status="not-afk")],
    }))
    preview = activity.preview(BASE + timedelta(seconds=90), [])
    assert preview["matched_count"] == 0 and preview["changed_count"] == 1
    assert {example["next_category"]: example["seconds"] for example in preview["examples"]} == {"slacking": 90}


def test_application_groups_cover_workstation_tools_and_apply_custom_overrides(tmp_path):
    groups = [category.as_dict() for category in DEFAULT_CATEGORIES]
    groups.append({
        "id": "design-review", "name": "设计评审", "role": "neutral", "color": "#647abc",
        "apps": ["review-viewer.exe"], "title_keywords": ["库存看板"], "domains": ["https://v2ex.com/"],
    })
    settings = Settings(paper_dir=tmp_path, activity_categories=groups, aw_hostname=HOST)
    windows = [
        ("Origin64.exe", "论文图"), ("KISSsoft.exe", "齿轮传动"), ("abqcae-k.exe", "有限元"),
        ("Cursor.exe", "代码"), ("T3 Code (Beta).exe", "对话"), ("Quark.exe", "首页"),
        ("review-viewer.exe", "测量数据"), ("Excel.exe", "库存看板"),
        ("chrome.exe", "https://www.v2ex.com/go/share"), ("chrome.exe", "热门 - 哔哩哔哩"),
        ("chrome.exe", "齿轮设计教程 - 哔哩哔哩"), ("steam.exe", "游戏库"),
    ]
    activity = Activity(settings, transport=server({WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus")}, {
        WINDOW: [event(index, 60, app=app, title=title) for index, (app, title) in enumerate(windows)],
        AFK: [event(0, 720, status="not-afk")],
    }))
    result = activity.get(BASE, BASE + timedelta(minutes=12))
    assert [span["category"] for span in result["spans"]] == [
        "office", "transmission", "transmission", "development", "development", "browser",
        "design-review", "design-review", "design-review", "slacking", "browser", "slacking",
    ]
    assert result["seconds"]["design-review"] == 180
    assert result["seconds"]["unknown"] == 0
    assert activity.role("design-review") == "neutral"
    assert activity.role("slacking") == "distraction"
    assert next(category for category in settings.activity_categories if category.id == "design-review").domains == ("v2ex.com",)


def test_categories_reject_reserved_ids_and_conflicting_app_owners(tmp_path):
    groups = [item.as_dict() for item in DEFAULT_CATEGORIES]
    with pytest.raises(ValidationError, match="写作和摸鱼分类必须保留"):
        Settings(paper_dir=tmp_path, activity_categories=groups[1:])
    with pytest.raises(ValidationError, match="请选择新的分类 ID"):
        Settings(paper_dir=tmp_path, activity_categories=[*groups, dict(groups[-1], id="unknown")])
    with pytest.raises(ValidationError, match="只能归到一个分类"):
        Settings(paper_dir=tmp_path, activity_categories=[*groups, dict(groups[-1], id="extra", apps=["WINWORD.EXE"])])


def test_bridge_short_gap_between_confirmed_streams(tmp_path):
    settings = Settings(paper_dir=tmp_path, aw_hostname=HOST)
    activity = Activity(settings, transport=server({WINDOW: bucket("currentwindow"), AFK: bucket("afkstatus")}, {
        WINDOW: [event(0, 10, app="origin.exe", title="论文图"), event(25 / 60, 10, app="matlab.exe", title="齿轮计算")],
        AFK: [event(0, 10, status="not-afk"), event(25 / 60, 10, status="not-afk")],
    }))
    result = activity.get(BASE, BASE + timedelta(seconds=35))
    assert result["seconds"]["office"] == 25
    assert result["seconds"]["transmission"] == 10
    assert result["spans"][1]["inferred"] is True
    assert result["spans"][1]["confirmed"] is False
