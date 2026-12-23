import json
from datetime import datetime, timedelta, timezone

import httpx
from docx import Document
from fastapi.testclient import TestClient
import pytest
import yaml

from paper_whip.config import Settings, load_settings
from paper_whip.planner import PaperPlan, chapter_progress
from paper_whip.web import create_app
from paper_whip.workspace import Workspace


ORIGIN = {"Origin": "http://127.0.0.1"}
PLAN = {"topic": "测试主题", "paper_type": "中文期刊", "target_words": 100,
        "deadline": "2031-06-01", "notes": "", "chapters": [
            {"title": "方法", "match_terms": ["Methods"], "target_words": 60,
             "deadline": "2031-05-15", "points": ["写清样本来源", "说明分析流程"]},
            {"title": "结果", "match_terms": ["Results"], "target_words": 40,
             "deadline": "2031-06-01", "points": ["报告主要指标", "解释结果变化"]},
        ]}


def document(path):
    value = Document()
    value.add_heading("Methods", 1)
    value.add_paragraph("本地正文标签")
    value.add_heading("Implementation", 2)
    value.add_paragraph("Alpha beta gamma.")
    value.save(path)


@pytest.fixture
def model_settings_client(tmp_path, monkeypatch):
    for name in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(paper_dir=tmp_path, data_dir=tmp_path / "data", reports_dir=tmp_path / "reports")
    workspace = Workspace(tmp_path / "config.yaml", settings)
    services = workspace.active()
    app = create_app(settings, services.tracker, services.reports, workspace=workspace)
    with TestClient(app, base_url="http://127.0.0.1", headers=ORIGIN) as client:
        yield client


@pytest.mark.parametrize(("reply", "status", "hint"), [
    (401, 401, "API 密钥"), (403, 403, "有权"), (404, 404, "模型名称"), (429, 429, "额度"),
    ("offline", 502, "网络和 API 地址"), ("timeout", 504, "7 秒"), (200, 502, "没有收到文字回复"),
])
def test_model_connection_explains_failures_without_echoing_secrets(
    model_settings_client, monkeypatch, tmp_path, caplog, reply, status, hint,
):
    def service(_transport, request):
        assert request.extensions["timeout"]["read"] == 7
        if reply == "offline":
            raise httpx.ConnectError("private-service-detail", request=request)
        if reply == "timeout":
            raise httpx.ReadTimeout("private-service-detail", request=request)
        if reply == 200:
            return httpx.Response(200, json={"choices": []})
        return httpx.Response(reply, json={"error": {"message": "private-service-detail sample-key"}})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", service)
    patch = {"llm_model": "sample", "llm_api_key": "sample-key", "llm_timeout": 7,
             "llm_base_url": "https://models.example.test/v1"}
    response = model_settings_client.post("/api/settings/test-llm", json=patch)
    assert response.status_code == status
    assert hint in response.json()["detail"]
    if isinstance(reply, int) and reply >= 400:
        assert f"HTTP {reply}" in response.json()["detail"]
    assert all(secret not in response.text + caplog.text for secret in ("private-service-detail", "sample-key"))
    assert not (tmp_path / ".env").exists()


def test_model_connection_and_save_require_explicit_key_on_origin_change(
    model_settings_client, monkeypatch, tmp_path,
):
    requests = []

    def service(_transport, request):
        requests.append((request.url.host, request.headers["Authorization"]))
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", service)
    web = model_settings_client
    path = tmp_path / "config.yaml"
    start = {"llm_base_url": "https://localhost/v1", "llm_api_key": "old-key", "llm_model": "sample"}
    web.put("/api/settings", json=start).raise_for_status()
    for address in ("http://localhost/v1", "https://localhost:8443/v1", "https://other.example.test/v1"):
        patch = {"llm_base_url": address}
        for result in (web.post("/api/settings/test-llm", json=patch), web.put("/api/settings", json=patch)):
            assert result.status_code == 422
            assert "重新填写 API 密钥" in result.json()["detail"]
            assert "old-key" not in result.text
    assert requests == [] and load_settings(path).llm_base_url == start["llm_base_url"]
    same = {"llm_base_url": "https://LOCALHOST:443/v2"}
    web.post("/api/settings/test-llm", json=same).raise_for_status()
    web.put("/api/settings", json=same).raise_for_status()
    replacement = {"llm_base_url": "https://other.example.test/v1", "llm_api_key": "new-key"}
    web.post("/api/settings/test-llm", json=replacement).raise_for_status()
    assert load_settings(path).llm_api_key.get_secret_value() == "old-key"
    web.put("/api/settings", json=replacement).raise_for_status()
    web.post("/api/settings/test-llm", json={}).raise_for_status()
    assert requests == [("localhost", "Bearer old-key"), ("other.example.test", "Bearer new-key"),
                        ("other.example.test", "Bearer new-key")]
    clear = {"llm_base_url": start["llm_base_url"], "llm_api_key": ""}
    assert web.post("/api/settings/test-llm", json=clear).status_code == 422
    assert web.put("/api/settings", json=clear).json()["llm_key_configured"] is False
    assert load_settings(path).llm_api_key is None


def test_settings_default_to_metadata_and_only_confirm_new_diff_opt_in(tmp_path):
    config_path = tmp_path / "config.yaml"
    settings = load_settings(config_path, allow_missing=True)
    assert settings.privacy_mode == "metadata_only" and not settings.share_activity_titles
    workspace = Workspace(config_path, settings)
    services = workspace.active()
    app = create_app(settings, services.tracker, services.reports, workspace=workspace)
    with TestClient(app, base_url="http://127.0.0.1") as web:
        patch = {"privacy_mode": "diff", "target_words": 500}
        for changes in [patch, {**patch, "confirm_diff": "true"}, {**patch, "confirm_diff": 1}]:
            assert web.put("/api/settings", headers=ORIGIN, json=changes).status_code == 422
        assert not config_path.exists()
        assert workspace.active().config.privacy_mode == "metadata_only"
        assert workspace.active().config.target_words is None
        response = web.put("/api/settings", headers=ORIGIN, json={**patch, "confirm_diff": True})
        assert response.json()["privacy_mode"] == "diff"
        assert "confirm_diff" not in response.json()
        assert "confirm_diff" not in yaml.safe_load(config_path.read_bytes())
        assert load_settings(config_path).privacy_mode == "diff"
        response = web.put("/api/settings", headers=ORIGIN, json={"toast_enabled": False})
        assert response.json()["privacy_mode"] == "diff"
        response = web.put("/api/settings", headers=ORIGIN, json={"privacy_mode": "metadata_only"})
        assert response.json()["privacy_mode"] == "metadata_only"
        assert web.put("/api/settings", headers=ORIGIN, json=patch).status_code == 422


def test_settings_plan_isolation_and_live_dashboard(tmp_path):
    config_path = tmp_path / "config.yaml"
    settings = Settings(paper_dir=tmp_path, data_dir=tmp_path / "private", reports_dir=tmp_path / "reports")
    selected = tmp_path / "目标论文.docx"
    another = tmp_path / "other.docx"
    document(selected)
    document(another)
    workspace = Workspace(config_path, settings)
    first = workspace.active()
    app = create_app(settings, first.tracker, first.reports, workspace=workspace)
    with TestClient(app, base_url="http://127.0.0.1") as web:
        assert web.put("/api/settings", headers={"Origin": "https://evil.test"}, json={"paper_file": str(selected)}).status_code == 403
        assert web.put("/api/settings", json={"paper_file": str(selected)}).status_code == 403
        assert web.get("/api/dashboard").json()["paper_file"] is None
        response = web.put("/api/settings", headers=ORIGIN,
                           json={"paper_file": str(selected), "llm_api_key": "local-test-secret", "llm_model": "sample", "toast_enabled": False})
        assert response.status_code == 200, response.text
        assert response.json()["llm_key_configured"] and "local-test-secret" not in response.text
        stored = load_settings(config_path)
        assert stored.paper_file == selected and stored.llm_api_key.get_secret_value() == "local-test-secret"
        assert "local-test-secret" not in config_path.read_text(encoding="utf-8")
        assert web.post("/api/control/snapshot", headers=ORIGIN).status_code == 200
        save_headers = {**ORIGIN, "X-Paper-Whip-Document": web.get("/api/dashboard").json()["document_id"]}
        invalid = {**PLAN, "target_words": 101}
        assert web.put("/api/plan", headers=save_headers, json=invalid).status_code == 422
        plan = {**PLAN, "target_images": 1, "target_tables": 3, "chapters": [
            {**PLAN["chapters"][0], "target_images": 1, "target_tables": 1},
            {**PLAN["chapters"][1], "target_tables": 2},
        ]}
        assert web.put("/api/plan", headers=save_headers, json={**plan, "target_tables": 4}).status_code == 422
        assert web.put("/api/plan", headers=save_headers, json=plan).status_code == 200
        with web.websocket_connect("ws://127.0.0.1/api/live", headers=ORIGIN) as channel:
            state = channel.receive_json()
            assert state["goal"]["target"] == 100
            assert state["chapters"][0]["current_words"] == 9
            assert state["chapters"][0]["target_images"] == 1
            assert {item["document"] for item in state["stats"]["sections"]} == {selected.name}
        assert web.put("/api/settings", headers=ORIGIN, json={"paper_file": str(another)}).status_code == 200
        assert web.get("/api/plan").json() is None
        assert web.put("/api/plan", headers=save_headers, json=PLAN).status_code == 409
        assert web.put("/api/settings", headers=ORIGIN, json={"paper_file": str(selected)}).status_code == 200
        assert web.get("/api/plan").json()["topic"] == PLAN["topic"]


def test_foreground_websocket_updates_without_rescanning_dashboard(tmp_path, monkeypatch):
    target = tmp_path / "paper.docx"
    document(target)
    settings = Settings(paper_file=target, data_dir=tmp_path / "data", reports_dir=tmp_path / "reports")
    workspace = Workspace(tmp_path / "config.yaml", settings)
    services = workspace.active()
    foreground = "writing"
    history_reads = []
    read_history = services.tracker.history

    def recorded_history(start, end):
        history_reads.append((start, end))
        return read_history(start, end)

    monkeypatch.setattr(services.tracker, "history", recorded_history)
    monkeypatch.setattr(services.activity, "live_category", lambda now, **context: foreground)
    app = create_app(settings, services.tracker, services.reports, workspace=workspace)
    with TestClient(app, base_url="http://127.0.0.1") as web:
        with web.websocket_connect("ws://127.0.0.1/api/live?foreground=1", headers=ORIGIN) as channel:
            assert not channel.receive_json()["status"]["supervision_enabled"]
            assert channel.receive_json() == {"type": "foreground", "category": None}
        services.runtime.set_supervision(True)
        history_reads.clear()
        with web.websocket_connect("ws://127.0.0.1/api/live?foreground=1", headers=ORIGIN) as channel:
            assert "production" in channel.receive_json()
            assert channel.receive_json() == {"type": "foreground", "category": "writing"}
            foreground = "research"
            assert channel.receive_json() == {"type": "foreground", "category": "research"}
            foreground = None
            assert channel.receive_json() == {"type": "foreground", "category": None}
            assert len(history_reads) == 1


def test_live_websocket_recovers_after_transient_history_error(tmp_path, monkeypatch):
    target = tmp_path / "paper.docx"
    document(target)
    settings = Settings(paper_file=target, data_dir=tmp_path / "data", reports_dir=tmp_path / "reports")
    workspace = Workspace(tmp_path / "config.yaml", settings)
    services = workspace.active()
    services.tracker.scan()
    read_history = services.tracker.history
    calls = 0

    def flaky_history(start, end):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("git exited with code 3221225794")
        return read_history(start, end)

    monkeypatch.setattr(services.tracker, "history", flaky_history)
    app = create_app(settings, services.tracker, services.reports, workspace=workspace)
    with TestClient(app, base_url="http://127.0.0.1") as web:
        with web.websocket_connect("ws://127.0.0.1/api/live", headers=ORIGIN) as channel:
            payload = channel.receive_json()
            assert "production" in payload
            assert payload["paper_file"] == str(target)
    assert calls == 2


def test_generate_draft_respects_metadata_privacy(tmp_path, monkeypatch):
    target = tmp_path / "draft.docx"
    document(target)
    settings = Settings(paper_file=target, data_dir=tmp_path / "data", reports_dir=tmp_path / "reports",
                        privacy_mode="metadata_only", llm_api_key="sample-key", llm_model="sample")
    workspace = Workspace(tmp_path / "config.yaml", settings)
    services = workspace.active()
    services.tracker.scan()
    seen = []

    def complete(system, inputs, operation):
        seen.append(inputs)
        if "chapter" in inputs:
            return json.dumps({"points": ["拟定表格", "补上图表说明"]})
        return json.dumps({"chapters": PLAN["chapters"]})

    monkeypatch.setattr(services.model, "complete_plan", complete)
    with TestClient(create_app(settings, services.tracker, services.reports, workspace=workspace), base_url="http://127.0.0.1") as web:
        inputs = {key: value for key, value in PLAN.items() if key != "chapters"}
        headers = {**ORIGIN, "X-Paper-Whip-Document": web.get("/api/dashboard").json()["document_id"]}
        response = web.post("/api/plan/generate", headers=headers, json={**inputs, "use_current_document": True})
        assert response.status_code == 200, response.text
        assert seen[0]["document_sections"][0] == {"section": "章节 1", "words": 6}
        assert "Methods" not in str(seen[0]) and "本地正文标签" not in str(seen[0])
        assert web.get("/api/plan").json() is None
        rewrite = web.post("/api/plan/rewrite", headers=ORIGIN, json={"plan": response.json(), "chapter_index": 1})
        assert rewrite.json()["points"] == ["拟定表格", "补上图表说明"]
        assert "结果" not in str(seen[1]) and not seen[1]["previous_points"]
        assert seen[1]["topic"] == PLAN["topic"]


def test_chapter_matching_prefers_nearest_explicit_heading():
    plan = PaperPlan.model_validate({**PLAN, "chapters": [PLAN["chapters"][0], {**PLAN["chapters"][1], "match_terms": ["Results", "3", "试验"]}]})
    assert plan.target_images == 0 and plan.target_tables == 0
    chapters = chapter_progress(plan, [
        {"path": "第 2 章 方法", "name": "第 2 章 方法", "total": 10, "images": 1},
        {"path": "第 2 章 方法 / 2.1 图表", "name": "2.1 图表", "total": 15, "tables": 3},
        {"path": "第 2 章 方法 / 2.2 Results", "name": "2.2 Results", "total": 20, "images": 2, "tables": 1},
        {"path": "第三章 讨论", "name": "第三章 讨论", "total": 7},
        {"path": "试验结果", "name": "试验结果", "total": 3},
    ])
    assert [chapter["current_words"] for chapter in chapters] == [25, 30]
    assert [chapter["current_images"] for chapter in chapters] == [1, 2]
    assert [chapter["current_tables"] for chapter in chapters] == [3, 1]


def test_settings_save_preserves_legacy_provider(tmp_path):
    target = tmp_path / "paper.docx"
    document(target)
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump({"paper_file": str(target), "llm_api_key": "synthetic-api-key",
                                    "llm_model": "synthetic-model"}), encoding="utf-8")
    (tmp_path / ".env").write_text("CUSTOM_SENTINEL=keep-me\n", encoding="utf-8")
    workspace = Workspace(path, load_settings(path))
    workspace.save_settings({"toast_enabled": False})
    settings = load_settings(path)
    assert settings.llm_model == "synthetic-model"
    assert settings.llm_api_key.get_secret_value() == "synthetic-api-key"
    assert "synthetic-api-key" not in path.read_text(encoding="utf-8")
    assert "CUSTOM_SENTINEL=keep-me" in (tmp_path / ".env").read_text(encoding="utf-8")


def test_quick_tag_route_saves_one_rule_and_preserves_existing_settings(tmp_path, monkeypatch):
    config_path = tmp_path / "config.yaml"
    settings = Settings(
        paper_dir=tmp_path, data_dir=tmp_path / "data", reports_dir=tmp_path / "reports", message_grace_minutes=4,
        activity_rules=[{"kind": "app", "value": "viewer.exe", "category": "research"}],
    )
    workspace = Workspace(config_path, settings)
    services = workspace.active()
    suggestion = {"app": "chrome.exe", "title": "Notes", "domain": "notes.test",
                  "seconds": 48, "kind": "domain", "pattern": "notes.test"}
    monkeypatch.setattr(services.activity, "unclassified",
                        lambda now: {"available": True, "browser_available": True, "activities": [suggestion]})
    app = create_app(settings, services.tracker, services.reports, workspace=workspace)
    with TestClient(app, base_url="http://127.0.0.1") as web:
        assert web.get("/api/activity/unclassified").json()["activities"] == [suggestion]
        tag = {"kind": suggestion["kind"], "value": "https://www.notes.test/private-path", "category": "routine"}
        assert web.post("/api/activity/rules", json=tag).status_code == 403
        response = web.post("/api/activity/rules", headers=ORIGIN, json=tag).raise_for_status().json()
        assert response["activity_rules"][-1] == {"kind": "domain", "value": suggestion["pattern"], "category": "routine"}
        assert response["message_grace_minutes"] == 4
        assert web.get("/api/dashboard").json()["activity_revision"] == 1
        web.post("/api/activity/rules", headers=ORIGIN, json=tag).raise_for_status()
        assert workspace.revision == 1
        web.post("/api/activity/rules", headers=ORIGIN, json={**tag, "category": "research"}).raise_for_status()
    stored = load_settings(config_path)
    assert [(rule.key, rule.category) for rule in stored.activity_rules] == [("viewer", "research"), ("notes.test", "research")]
    assert "private-path" not in config_path.read_text(encoding="utf-8")


def test_activity_rule_review_preview_hot_save_and_undo(tmp_path, monkeypatch):
    broad = {"kind": "domain", "value": "video.test", "category": "slacking"}
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.safe_dump({
        "paper_dir": ".", "data_dir": "data", "reports_dir": "reports", "aw_hostname": "paper-test",
        "llm_api_key": "test-local-provider", "activity_rules": [broad],
    }), encoding="utf-8")
    env_path = tmp_path / ".env"
    env_path.write_bytes(b"CUSTOM_SENTINEL=keep\n")
    settings = load_settings(config_path)
    workspace = Workspace(config_path, settings)
    services = workspace.active()
    workspace.running = True
    start = datetime(2026, 12, 9, 2, tzinfo=timezone.utc)

    class ReviewClock(datetime):
        @classmethod
        def now(cls, tz=None):
            current = start + timedelta(minutes=1)
            return current.astimezone(tz) if tz else current.replace(tzinfo=None)

    monkeypatch.setattr("paper_whip.web.datetime", ReviewClock)
    monkeypatch.setattr("paper_whip.workspace.datetime", ReviewClock)

    def window(offset, title):
        return {"timestamp": (start + timedelta(seconds=offset)).isoformat(), "duration": 20,
                "data": {"app": "chrome.exe", "title": title, "url": "https://video.test/a?key=private"}}

    def activitywatch(request):
        if request.url.path == "/api/0/buckets/":
            return httpx.Response(200, json={
                "window": {"type": "currentwindow", "hostname": "paper-test"},
                "afk": {"type": "afkstatus", "hostname": "paper-test"},
            })
        if request.url.path == "/api/0/buckets/window/events":
            return httpx.Response(200, json=[window(0, "齿轮建模"), window(20, "游戏实况")])
        if request.url.path == "/api/0/buckets/afk/events":
            return httpx.Response(200, json=[
                {"timestamp": start.isoformat(), "duration": 40, "data": {"status": "not-afk"}}
            ])
        return httpx.Response(404)

    services.activity.transport = httpx.MockTransport(activitywatch)

    def unexpected_restart():
        raise AssertionError("Rule edits must not restart collection")

    monkeypatch.setattr(services.runtime, "start", unexpected_restart)
    monkeypatch.setattr(services.runtime, "stop", unexpected_restart)
    rule = {"kind": "title", "value": "建模", "category": "research",
            "scope": {"kind": "domain", "value": "https://www.video.test/watch"}}
    app = create_app(settings, services.tracker, services.reports, workspace=workspace)
    with TestClient(app, base_url="http://127.0.0.1") as web:
        review = web.get("/api/activity/review").raise_for_status().json()
        assert review["available"]
        assert {item["title"]: item["category"] for item in review["activities"]} == {
            "齿轮建模": "slacking", "游戏实况": "slacking",
        }
        assert "key=private" not in str(review)
        preview = web.post("/api/activity/rules/preview", headers=ORIGIN, json={"rule": rule}).raise_for_status().json()
        assert preview["matched_count"] == preview["changed_count"] == 1
        assert preview["matched_seconds"] == preview["changed_seconds"] == 20
        assert [item["title"] for item in preview["examples"]] == ["齿轮建模"]
        assert [item.model_dump(mode="json") for item in load_settings(config_path).activity_rules] == [broad]

        def refuse_write(path, data):
            raise PermissionError("test")

        with monkeypatch.context() as failure:
            failure.setattr("paper_whip.workspace._write", refuse_write)
            response = web.post("/api/activity/rules/change", headers=ORIGIN, json={"rule": rule})
            assert response.status_code == 502
            assert "未保存" in response.json()["detail"]
            assert workspace.active() is services and workspace.revision == 0
        saved = web.post("/api/activity/rules/change", headers=ORIGIN, json={"rule": rule}).raise_for_status().json()
        saved_rule = {**rule, "scope": {"kind": "domain", "value": "video.test"}}
        assert saved["rules"] == [broad, saved_rule]
        assert "test-local-provider" not in str(saved)
        assert workspace.active().runtime is services.runtime
        assert workspace.active().tracker is services.tracker
        assert workspace.active().activity is not services.activity
        assert workspace.active().activity is services.runtime.activity is services.reports.activity
        revised = web.get("/api/activity/review").raise_for_status().json()["activities"]
        categories = {item["title"]: item["category"] for item in revised}
        assert categories == {"齿轮建模": "office", "游戏实况": "slacking"}
        assert web.get("/api/dashboard").raise_for_status().json()["activity_revision"] == 1
        assert env_path.read_bytes() == b"CUSTOM_SENTINEL=keep\n"
        assert load_settings(config_path).llm_api_key.get_secret_value() == "test-local-provider"
        assert [item.model_dump(mode="json") for item in load_settings(config_path).activity_rules] == saved["rules"]

        edit = {"rule": {**saved_rule, "category": "routine"}, "previous": saved_rule}
        changed = web.post("/api/activity/rules/change", headers=ORIGIN, json=edit).raise_for_status().json()
        assert changed["rules"] == [broad, edit["rule"]]
        assert web.post("/api/activity/rules/change", headers=ORIGIN, json=edit).status_code == 409
        assert web.post("/api/activity/rules/undo", headers=ORIGIN, json={"token": saved["undo_token"]}).status_code == 409
        undone = web.post("/api/activity/rules/undo", headers=ORIGIN, json={"token": changed["undo_token"]}).raise_for_status().json()
        assert undone["rules"] == [broad, saved_rule]
        assert web.post("/api/activity/rules/undo", headers=ORIGIN, json={"token": changed["undo_token"]}).status_code == 409

        collide = {"rule": broad, "previous": saved_rule}
        assert web.post("/api/activity/rules/change", headers=ORIGIN, json=collide).status_code == 409
        assert web.post("/api/activity/rules/change", headers=ORIGIN, json={"rule": None}).status_code == 422
        removed = web.post("/api/activity/rules/change", headers=ORIGIN,
                           json={"rule": None, "previous": saved_rule}).raise_for_status().json()
        assert removed["rules"] == [broad]
        identical = web.post("/api/activity/rules/change", headers=ORIGIN, json={"rule": broad}).raise_for_status().json()
        assert identical["undo_token"] is None
        restored = web.post("/api/activity/rules/undo", headers=ORIGIN, json={"token": removed["undo_token"]}).raise_for_status().json()
        assert restored["rules"] == [broad, saved_rule]

        # Older clients can still write a whole rule list without resetting the collector.
        assert web.put("/api/settings", headers=ORIGIN, json={"activity_rules": [broad]}).raise_for_status().json()["activity_rules"] == [broad]
        assert workspace.active().runtime is services.runtime
        assert workspace.active().tracker is services.tracker


def test_activity_categories_hot_save_reclassifies_history_and_preserves_rules(tmp_path, monkeypatch):
    source_rule = {"kind": "app", "value": "viewer.exe", "category": "research"}
    scoped_rule = {"kind": "title", "value": "参数", "category": "research",
                   "scope": {"kind": "app", "value": "viewer.exe"}}
    config_path = tmp_path / "config.yaml"
    document(tmp_path / "paper.docx")
    config_path.write_text(yaml.safe_dump({
        "paper_file": "paper.docx", "data_dir": "data", "reports_dir": "reports", "aw_hostname": "paper-test",
        "activity_rules": [source_rule, scoped_rule],
    }), encoding="utf-8")
    env_path = tmp_path / ".env"
    env_path.write_bytes(b"CUSTOM_SENTINEL=keep\n")
    settings = load_settings(config_path)
    workspace = Workspace(config_path, settings)
    services = workspace.active()
    start = datetime(2026, 12, 9, 2, tzinfo=timezone.utc)

    class HistoryClock(datetime):
        @classmethod
        def now(cls, tz=None):
            current = start + timedelta(minutes=1)
            return current.astimezone(tz) if tz else current.replace(tzinfo=None)

    monkeypatch.setattr("paper_whip.web.datetime", HistoryClock)

    def activitywatch(request):
        if request.url.path == "/api/0/buckets/":
            return httpx.Response(200, json={
                "window": {"type": "currentwindow", "hostname": "paper-test"},
                "afk": {"type": "afkstatus", "hostname": "paper-test"},
            })
        if request.url.path == "/api/0/buckets/window/events":
            return httpx.Response(200, json=[
                {"timestamp": start.isoformat(), "duration": 20, "data": {"app": "viewer.exe", "title": "结果"}},
                {"timestamp": (start + timedelta(seconds=20)).isoformat(), "duration": 20,
                 "data": {"app": "viewer.exe", "title": "参数"}},
            ])
        if request.url.path == "/api/0/buckets/afk/events":
            return httpx.Response(200, json=[
                {"timestamp": start.isoformat(), "duration": 40, "data": {"status": "not-afk"}},
            ])
        return httpx.Response(404)

    services.activity.transport = httpx.MockTransport(activitywatch)
    app = create_app(settings, services.tracker, services.reports, workspace=workspace)
    route = "/api/activity/categories"
    history_route = "/api/activity/history?days=1"
    custom = {"id": "analysis", "name": "数值分析", "color": "#479bbc", "role": "work", "apps": ["Viewer"]}

    with TestClient(app, base_url="http://127.0.0.1") as web:
        original = web.get(route).raise_for_status().json()
        assert original["rules"] == [source_rule, scoped_rule]
        assert [item["id"] for item in original["categories"]] == [
            "writing", "office", "transmission", "development", "browser", "slacking",
        ]
        empty_history = web.get(history_route).raise_for_status().json()["days"][0]
        assert empty_history["supervised_seconds"] == empty_history["seconds"]["office"] == 0
        services.runtime.set_supervision(True, start)
        for seconds in (10, 20, 30):
            services.runtime.supervision.checkpoint(start + timedelta(seconds=seconds))
        services.runtime.set_supervision(False, start + timedelta(seconds=40))
        initial_history = web.get(history_route).raise_for_status().json()
        assert initial_history["days"][0]["supervised_seconds"] == initial_history["days"][0]["seconds"]["office"] == 40
        edit = {"categories": [*original["categories"], custom], "revision": original["revision"]}
        assert web.post(route, json=edit).status_code == 403
        saved = web.post(route, headers=ORIGIN, json=edit).raise_for_status().json()
        assert saved["categories"][-1] == {**custom, "title_keywords": [], "domains": []}
        assert saved["rules"] == [{**source_rule, "category": "analysis"}, scoped_rule]
        assert web.post(route, headers=ORIGIN, json=edit).status_code == 409
        assert web.get("/api/dashboard").raise_for_status().json()["activity_categories"] == [
            *saved["categories"], *initial_history["activity_categories"][-2:],
        ]
        history = web.get(history_route).raise_for_status().json()
        assert history["days"][0]["seconds"]["analysis"] == history["days"][0]["seconds"]["office"] == 20
        assert workspace.active().runtime is services.runtime
        assert workspace.active().reports is services.reports
        assert workspace.active().tracker is services.tracker
        assert workspace.active().activity is services.runtime.activity is services.reports.activity
        assert env_path.read_bytes() == b"CUSTOM_SENTINEL=keep\n"
        persisted = load_settings(config_path)
        assert persisted.activity_categories[-1].id == "analysis"
        assert [rule.model_dump(mode="json") for rule in persisted.activity_rules] == saved["rules"]

        renamed = {**saved["categories"][-1], "name": "建模分析", "color": "#8940ae", "role": "neutral"}
        updated = web.post(route, headers=ORIGIN, json={
            "categories": [*saved["categories"][:-1], renamed], "revision": saved["revision"],
        }).raise_for_status().json()
        assert updated["categories"][-1] == renamed
        assert web.get(history_route).raise_for_status().json()["activity_categories"][-3] == renamed

        advanced = web.post("/api/activity/rules/change", headers=ORIGIN, json={
            "rule": {**source_rule, "category": "office"}, "previous": updated["rules"][0],
        }).raise_for_status().json()
        assert advanced["rules"][0]["category"] == "office"
        restored = web.post(route, headers=ORIGIN, json={
            "categories": updated["categories"], "revision": web.get(route).json()["revision"], "assign_app": "viewer.exe",
        }).raise_for_status().json()
        assert restored["rules"] == updated["rules"]

        remove = {"categories": original["categories"], "revision": restored["revision"]}
        assert web.post(route, headers=ORIGIN, json=remove).status_code == 422
        assert web.post(route, headers=ORIGIN, json={**remove, "categories": original["categories"][1:]}).status_code == 422
        removed = web.post(route, headers=ORIGIN, json={
            **remove, "reassign": {"analysis": "office"},
        }).raise_for_status().json()
        assert removed["categories"] == original["categories"]
        assert removed["rules"] == [{**source_rule, "category": "office"}, scoped_rule]

        migrated = web.post(route, headers=ORIGIN, json={
            "categories": [item for item in removed["categories"] if item["id"] != "office"],
            "revision": removed["revision"], "reassign": {"office": "transmission"},
        }).raise_for_status().json()
        assert migrated["rules"] == [{**rule, "category": "transmission"} for rule in removed["rules"]]
