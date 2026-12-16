import os
from datetime import datetime, timedelta

from docx import Document
from fastapi.testclient import TestClient
import pytest

from paper_whip.activity import Activity
from paper_whip.config import Settings, load_settings
from paper_whip.docx_tracker import Tracker
from paper_whip.web import create_app
from paper_whip.workspace import Workspace, paper_key


def draft(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    document = Document()
    document.add_heading("引言", 1)
    document.add_paragraph(text)
    document.save(path)
    return path


@pytest.fixture
def desktop(tmp_path):
    path = tmp_path / "config.yaml"
    settings = load_settings(path, allow_missing=True)
    workspace = Workspace(path, settings)
    active = workspace.active()
    app = create_app(settings, active.tracker, active.reports, active.runtime, workspace=workspace)
    origin = "http://127.0.0.1"
    with TestClient(app, base_url=origin, headers={"Origin": origin}) as client:
        yield client, workspace


def test_directory_opt_in_filters_snapshot_export_and_resume(desktop, tmp_path):
    client, workspace = desktop
    folder = tmp_path / "论文"
    first = draft(folder / "引言.docx", "初稿")
    other = draft(folder / "第二章" / "数据.docx", "样本与数据")
    for name in ["~$引言.docx", ".~引言.docx", "云端.tmp.docx", "~WPS.docx", "同步.tmp",
                 "BaCkUp/旧稿.docx", "第二章/备份/数据.docx", "资料/书目.docx"]:
        draft(folder / name, "不要统计")
    assert client.put("/api/settings", json={"directory_mode": True}).status_code == 422
    assert client.put("/api/settings", json={"directory_mode": True, "paper_dir": str(folder),
                                            "excluded_dirs": ["备份", "backup", "资料"]}).is_success
    assert client.post("/api/control/snapshot").is_success
    dashboard = client.get("/api/dashboard").json()
    assert dashboard["paper_file"] == str(folder) and dashboard["directory_mode"]
    assert dashboard["stats"]["total"] == 7
    key = dashboard["document_id"]
    headers = {"X-Paper-Whip-Document": key}
    assert key == paper_key(load_settings(workspace.path)) == workspace.active().runtime.supervision.document
    assert workspace.active().tracker.data_dir != workspace.base.data_dir
    assert workspace.active().activity._document_names() == {"引言", "引言.docx", "数据", "数据.docx"}
    plan = dict(topic="标题", paper_type="硕士论文", target_words=1000, deadline="2030-01-01",
                chapters=[dict(title="引言", target_words=1000, deadline="2030-01-01")])
    client.put("/api/plan", headers=headers, json=plan).raise_for_status()
    snapshot, = client.get("/api/snapshots").json()["snapshots"]
    assert set(snapshot["files"]) == {first.name, "第二章/数据.docx"}
    endpoint = f"/api/snapshots/{snapshot['oid']}/export"
    copy = tmp_path / "恢复的第二章.docx"
    assert client.post(endpoint, headers=headers, json={"path": str(copy)}).status_code == 422
    assert client.post(endpoint, headers=headers, json={"path": str(folder / "副本.docx"), "file": first.name}).status_code == 422
    assert client.post(endpoint, headers=headers, json={"path": str(copy), "file": "第二章/数据.docx"}).is_success
    assert copy.read_bytes() == other.read_bytes()
    client.put("/api/settings", json={"directory_mode": False, "paper_file": str(first)}).raise_for_status()
    assert not workspace.base.directory_mode and workspace.active().plan is None
    assert client.post(endpoint, headers=headers, json={"path": str(copy)}).status_code == 409
    client.put("/api/settings", json={"directory_mode": True, "paper_dir": str(folder)}).raise_for_status()
    assert paper_key(workspace.base) == key and workspace.active().plan.topic == "标题"


def test_save_as_keeps_baseline_plan_notes_and_immutable_copies(desktop, tmp_path):
    client, workspace = desktop
    old = draft(tmp_path / "论文_0315.docx", "真实")
    original = old.read_bytes()
    client.put("/api/settings", json={"paper_file": str(old)}).raise_for_status()
    first = workspace.active().tracker
    now = datetime.now(first.tz)
    assert first.scan(now - timedelta(days=1))
    key = paper_key(workspace.base)
    headers = {"X-Paper-Whip-Document": key}
    plan = dict(topic="标题", paper_type="硕士论文", target_words=1000, deadline="2030-01-01",
                chapters=[dict(title="引言", target_words=1000, deadline="2030-01-01")])
    client.put("/api/plan", headers=headers, json=plan).raise_for_status()
    new = draft(tmp_path / "论文_0316_导师修改版.docx", "真实改写")
    os.utime(old, (new.stat().st_mtime - 10,) * 2)
    draft(tmp_path / "不相干的论文.docx", "其他")
    draft(tmp_path / "~$论文_0316.docx", "忽略")
    assert client.get("/api/tracking/new-draft").json() == {"source": str(old), "suggestion": str(new)}
    patch = {"paper_file": str(new), "continue_from": str(old)}
    client.put("/api/settings", json=patch).raise_for_status()
    assert client.put("/api/settings", json=patch).status_code == 409
    assert client.post("/api/control/snapshot").is_success
    second = workspace.active().tracker
    assert second.repo == first.repo and workspace.active().plan.topic == "标题"
    day = second.day(now.date())
    assert day["files_changed"] == [new.name] and "引言" not in day["diff"]
    assert {section["document"] for section in day["previous"]["sections"]} == {new.name}
    restored = Workspace(workspace.path, load_settings(workspace.path))
    assert paper_key(restored.base) == key and restored.active().plan == workspace.active().plan
    assert client.get("/api/dashboard").json()["production"]["metrics"]["words"]["delta"] == 2
    page = client.get("/api/snapshots?limit=1", headers=headers).json()
    recent, = page["snapshots"]
    assert recent["words"] == 2 and recent["files"] == [new.name] and not recent["baseline"]
    earlier = client.get("/api/snapshots", params={"before": page["before"]}, headers=headers).json()
    baseline, = earlier["snapshots"]
    assert earlier["before"] is None and baseline["words"] == 0 and baseline["baseline"]
    url = f"/api/snapshots/{baseline['oid']}"
    assert client.put(url + "/note", headers=headers, json={"note": "提交前"}).is_success
    assert client.get("/api/snapshots").json()["snapshots"][-1]["note"] == "提交前"
    copy = tmp_path / "恢复.docx"
    assert client.post(url + "/export", json={"path": str(copy)}).status_code == 409
    assert client.post(url + "/export", headers={**headers, "Origin": "https://example.com"},
                       json={"path": str(copy)}).status_code == 403
    for invalid in [new, old, tmp_path / "foo.txt", workspace.base.data_dir / "副本.docx", "relative.docx"]:
        assert client.post(url + "/export", headers=headers, json={"path": str(invalid)}).status_code == 422
    for revision in ["HEAD", "-h", recent["oid"][:12], "f"*40]:
        assert client.post(f"/api/snapshots/{revision}/export", headers=headers, json={"path": str(copy)}).status_code == 422
    assert client.post(url + "/export", headers=headers, json={"path": str(copy), "file": "../a.docx"}).status_code == 422
    assert not copy.exists()
    assert client.post(url + "/export", headers=headers, json={"path": str(copy)}).is_success
    assert client.post(f"/api/snapshots/{recent['oid']}/export", headers=headers, json={"path": str(copy)}).status_code == 422
    assert old.read_bytes() == copy.read_bytes() == original != new.read_bytes()
    new.unlink()
    assert client.post(url + "/export", headers=headers, json={"path": str(new)}).status_code == 422
    assert not new.exists()


def test_existing_workspace_cannot_be_rebound(desktop, tmp_path):
    client, workspace = desktop
    a = draft(tmp_path / "引言.docx", "甲")
    b = draft(tmp_path / "结果.docx", "乙")
    client.put("/api/settings", json={"paper_file": str(a)}).raise_for_status()
    key = paper_key(workspace.base)
    client.put("/api/settings", json={"paper_file": str(b)}).raise_for_status()
    assert client.put("/api/settings", json={"paper_file": str(a), "continue_from": str(b)}).status_code == 422
    assert client.put("/api/settings", json={"document_links": {"abc": "../bad"}}).status_code == 422
    assert client.put("/api/settings", json={"paper_file": str(a)}).is_success
    assert paper_key(workspace.base) == key


def test_manual_paths_permissions_and_missing_folder_recovery(desktop, tmp_path, monkeypatch):
    client, workspace = desktop
    folder = tmp_path / "原论文"
    source = draft(folder / "第一章.docx", "初稿")
    payload = {"directory_mode": True, "paper_dir": str(folder)}
    for invalid in ["", ".", "..", str(folder / "missing"), str(source), str(source.anchor)]:
        assert client.put("/api/settings", json={**payload, "paper_dir": invalid}).status_code == 422
    with monkeypatch.context() as patch:
        def forbidden(*args):
            raise PermissionError()
        patch.setattr(os, "scandir", forbidden)
        assert client.put("/api/settings", json=payload).status_code == 422
    assert not workspace.base.tracked_path
    client.put("/api/settings", json={**payload, "paper_dir": '  "' + str(folder) + '" '}).raise_for_status()
    tracker = workspace.active().tracker
    tracker.scan()
    version, = tracker.snapshots()["snapshots"]
    original = source.read_bytes()
    folder.rename(tmp_path / "不在原位置")
    unavailable = Workspace(workspace.path, load_settings(workspace.path)).active().tracker
    target = tmp_path / "历史文稿.docx"
    unavailable.start()
    try:
        unavailable.export_snapshot(version["oid"], target)
    finally:
        unavailable.stop()
    assert target.read_bytes() == original
    client.put("/api/settings", json={"directory_mode": False, "paper_file": '"' + str(target) + '"'}).raise_for_status()
    assert workspace.base.paper_file == target


def test_wps_titles_and_partial_cloud_save(tmp_path):
    selected = draft(tmp_path / "论文.docx", "稿件")
    settings = Settings(paper_file=selected, data_dir=tmp_path / "data")
    activity = Activity(settings)
    names = activity._document_names()
    for title in ["*论文.docx - WPS Office", "【云文档】论文.docx [兼容模式] [只读] - WPS文字",
                  "论文.docx* - 已保存 - WPS Office", "论文 - WPS 文字"]:
        assert activity._classify("wps.exe", title, "", names)[0] == "writing"
    for title in ["论文_旧版.docx - WPS Office", "其他.docx - WPS Office", "搜索论文.docx - WPS Office",
                  "论文(副本) - WPS 文字"]:
        assert activity._classify("wps.exe", title, "", names)[0] != "writing"
    tracker = Tracker(settings)
    assert tracker.scan()
    selected.write_bytes(b"partial file")
    assert not tracker.scan() and tracker._retry
    draft(tmp_path / "cloud.tmp", "稿件保存成功").replace(selected)
    assert tracker.scan() and not tracker._retry
    assert tracker.snapshots()["snapshots"][0]["words"] == 4
