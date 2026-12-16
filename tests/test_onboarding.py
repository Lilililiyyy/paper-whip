from datetime import datetime, timedelta
from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient
import pytest

from paper_whip.activity import Activity
from paper_whip.activity_categories import DEFAULT_CATEGORIES, academic_categories
from paper_whip.config import Settings, load_settings
from paper_whip.onboarding import SAMPLE
from paper_whip.web import create_app
from paper_whip.workspace import Workspace


ORIGIN = {"Origin": "http://127.0.0.1"}


@pytest.fixture
def wizard(tmp_path, monkeypatch):
    for name in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "WEBHOOK_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("paper_whip.onboarding.documents_directory", lambda: tmp_path / "Documents")
    path = tmp_path / "config.yaml"
    settings = load_settings(path, allow_missing=True)
    workspace = Workspace(path, settings)
    services = workspace.active()
    app = create_app(settings, services.tracker, services.reports, workspace=workspace)
    deadline = (datetime.now(settings.tz).date() + timedelta(days=4)).isoformat()
    with TestClient(app, base_url=ORIGIN["Origin"]) as web:
        yield workspace, web, {"demo": True, "revision": 0, "target_words": 1780, "deadline": deadline,
                               "persona": "毒舌督工", "import_outline": True}


def test_general_defaults_and_presets_match_applications(tmp_path):
    path = tmp_path / "config.yaml"
    fresh = load_settings(path, allow_missing=True)
    assert fresh.activity_categories == academic_categories("general")
    assert not {"transmission", "development"}.intersection(group.id for group in fresh.activity_categories)
    path.write_text("paper_dir: .\n", encoding="utf-8")
    assert load_settings(path).activity_categories == DEFAULT_CATEGORIES
    for key, app, category in [
        ("general", "NoteExpress.exe", "office"), ("general", "rstudio.exe", "analysis"),
        ("engineering", "KISSsoft.exe", "transmission"), ("computing", "Code.exe", "development"),
        ("humanities", "StataMP-64.exe", "humanities"), ("medicine", "ImageJ-win64.exe", "medicine"),
    ]:
        settings = Settings(paper_dir=tmp_path, activity_categories=academic_categories(key))
        activity = Activity(settings)
        assert activity._classify(app, "", "", set())[0] == category
        assert activity._classify("msedge.exe", "", "www.cnki.net", set())[0] == "office"


def test_demo_creates_independent_copy_plan_and_baseline(wizard, tmp_path, monkeypatch):
    workspace, web, body = wizard
    target = tmp_path / "Documents" / "论文小皮鞭"
    options = web.get("/api/onboarding").json()
    assert options["demo_available"] and len(options["presets"]) == 5
    assert not target.exists() and not workspace.path.exists()
    target.mkdir(parents=True)
    old = target / SAMPLE.name
    old.write_bytes(b"previous demo")
    opened = []
    monkeypatch.setattr("paper_whip.workspace.os.startfile", opened.append, raising=False)
    assert web.post("/api/onboarding/open-demo", headers=ORIGIN).status_code == 422
    with_running = {**body, "preset": "medicine"}
    workspace.start()
    try:
        response = web.post("/api/onboarding", headers=ORIGIN, json=with_running)
        assert response.is_success, response.text
        selected = Path(response.json()["paper_file"])
        assert selected.parent == target and selected != old and old.read_bytes() == b"previous demo"
        assert selected.read_bytes() == SAMPLE.read_bytes()
        assert not response.json()["warnings"] and not opened
        assert web.post("/api/onboarding/open-demo").status_code == 403
        assert web.post("/api/onboarding/open-demo", headers=ORIGIN).is_success
        assert opened == [selected]
        saved = load_settings(workspace.path)
        assert saved.persona == "毒舌督工" and saved.activity_categories == academic_categories("medicine")
        assert saved.paper_file == selected and saved.target_words is None
        assert saved.privacy_mode == "metadata_only"
        plan = web.get("/api/plan").json()
        assert plan["target_words"] == 1780 and plan["target_images"] == plan["target_tables"] == 6
        assert len(plan["chapters"][0]["tasks"]) == 2
        dashboard = web.get("/api/dashboard").json()
        assert dashboard["last_snapshot"] and dashboard["goal"]["current"] == 280
        assert dashboard["goal"]["daily_goal"] == 300 and dashboard["goal"]["delta"] == 0
        assert not dashboard["status"]["supervision_enabled"]
        assert web.post("/api/onboarding", headers=ORIGIN, json={**body, "revision": 1}).status_code == 409
        assert len(list(target.iterdir())) == 2
        doc = Document(selected)
        doc.add_paragraph("初稿")
        doc.save(selected)
        assert web.post("/api/onboarding/open-demo", headers=ORIGIN).status_code == 422
        assert web.post("/api/control/snapshot", headers=ORIGIN).is_success
        assert web.get("/api/dashboard").json()["goal"]["delta"] == 2
    finally:
        workspace.stop()
    restarted = Workspace(workspace.path, load_settings(workspace.path))
    assert restarted.active().config.target_words == 1780
    other = tmp_path / "new.docx"
    Document().save(other)
    restarted.save_settings({"paper_file": str(other)})
    assert restarted.active().plan is None and restarted.active().config.target_words is None


def test_real_doc_outline_and_saved_plan_take_precedence(wizard, tmp_path):
    workspace, web, body = wizard
    target = tmp_path / "研究记录.docx"
    doc = Document()
    doc.add_heading("方法", 1)
    doc.add_paragraph("测试")
    doc.add_heading("结果", 1)
    doc.add_heading("对比", 2)
    doc.save(target)
    original = target.read_bytes()
    body.update(demo=False, paper_file=str(target), target_words=101, preset="engineering")
    saved = web.post("/api/onboarding", headers=ORIGIN, json=body)
    assert saved.is_success, saved.text
    plan = web.get("/api/plan").json()
    assert [item["target_words"] for item in plan["chapters"]] == [51, 50]
    assert plan["chapters"][1]["tasks"][0]["title"] == "对比"
    assert original == target.read_bytes() and not (tmp_path / "Documents").exists()
    workspace.save_settings({"paper_file": None})
    assert web.get("/api/onboarding").json()["presets"] == []
    resumed = web.post("/api/onboarding", headers=ORIGIN,
                       json={**body, "target_words": 80, "preset": "computing", "revision": workspace.revision})
    assert resumed.is_success and resumed.json()["warnings"]
    assert web.get("/api/plan").json() == plan
    assert workspace.base.activity_categories == academic_categories("engineering")


def test_no_headings_falls_back_to_whole_document_and_keeps_custom_rules(wizard, tmp_path):
    workspace, web, body = wizard
    workspace.save_settings({"activity_rules": [{"kind": "app", "value": "example", "category": "office"}]})
    target = tmp_path / "待写.docx"
    doc = Document()
    doc.add_paragraph("前言")
    doc.save(target)
    before = workspace.public_activity_categories()
    assert not web.get("/api/onboarding").json()["presets"]
    body.update(demo=False, paper_file=str(target), preset="medicine", revision=workspace.revision)
    response = web.post("/api/onboarding", headers=ORIGIN, json=body)
    assert response.is_success and response.json()["warnings"]
    assert workspace.public_activity_categories() == {**before, "revision": before["revision"] + 1}
    doc.add_heading("方法", 1)
    doc.add_paragraph("测试")
    doc.save(target)
    assert web.post("/api/control/snapshot", headers=ORIGIN).is_success
    chapter, = web.get("/api/dashboard").json()["chapters"]
    assert chapter["title"] == "全文" and chapter["current_words"] == 4


def test_invalid_stale_and_cross_origin_submissions_have_no_effect(wizard, tmp_path):
    workspace, web, body = wizard
    assert web.post("/api/onboarding", json=body).status_code == 403
    assert web.post("/api/onboarding", headers={"Origin": "https://example.org"}, json=body).status_code == 403
    assert web.post("/api/onboarding", headers=ORIGIN, json={**body, "revision": 1}).status_code == 409
    for changes in ({"demo": False}, {"preset": "missing"}, {"target_words": 0}, {"deadline": "2000-01-01"},
                    {"paper_file": "also.docx"}, {"demo": False, "paper_file": "missing.docx"},
                    {"privacy_mode": "diff"}, {"llm_api_key": "example"}):
        assert web.post("/api/onboarding", headers=ORIGIN, json={**body, **changes}).status_code == 422
    assert not workspace.path.exists() and not (tmp_path / "Documents").exists()
    workspace.save_settings({"directory_mode": True, "paper_dir": str(tmp_path)})
    assert web.post("/api/onboarding", headers=ORIGIN,
                    json={**body, "revision": workspace.revision}).status_code == 409


def test_failed_initial_plan_rolls_back_and_removes_untouched_demo(wizard, tmp_path, monkeypatch):
    workspace, web, body = wizard

    def fail(*args):
        raise OSError("simulated write failure")

    monkeypatch.setattr(workspace.plans, "save", fail)
    workspace.start()
    try:
        response = web.post("/api/onboarding", headers=ORIGIN, json=body)
        assert response.status_code == 422
        assert workspace.revision == 0 and workspace.active().config.paper_file is None
        assert not workspace.path.exists() and not list((tmp_path / "Documents").rglob("*.docx"))
        assert not workspace.active().runtime.status()["supervision_enabled"]
    finally:
        workspace.stop()
