import base64
import os
import shutil
import sqlite3
import subprocess
import time
from contextlib import closing
from threading import Event
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from types import SimpleNamespace

import pytest
from docx import Document
from docx.oxml import OxmlElement

from paper_whip.config import Settings, load_settings
from paper_whip.docx_tracker import Tracker

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+gU6sAAAAASUVORK5CYII="
)
TZ = timezone(timedelta(hours=8))
DAY = date(2026, 12, 9)


def save_draft(path, content):
    doc = Document()
    doc.add_heading("第一章 引言", level=1)
    doc.add_paragraph(content)
    doc.add_heading("1.1 数据", level=2)
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "样品 sample"
    table.cell(0, 1).text = "试验 test"
    para = doc.add_paragraph()
    para.add_run().add_picture(BytesIO(PNG))
    equation = OxmlElement("m:oMath")
    expression = OxmlElement("m:r")
    symbol = OxmlElement("m:t")
    symbol.text = "x"
    expression.append(symbol)
    equation.append(expression)
    para._p.append(equation)
    doc.add_heading("参考文献", level=1)
    doc.add_paragraph("私有引文 secret references")
    doc.add_heading("不可计数", level=2)
    doc.add_paragraph("多余引文 more references")
    doc.add_heading("附录", level=1)
    doc.add_paragraph("附录 A")
    doc.save(path)


@pytest.fixture
def settings(tmp_path):
    if not shutil.which("git") or not shutil.which("pandoc"):
        pytest.skip("Git and Pandoc are required for document tracking")
    paper_dir = tmp_path / "论文目录"
    paper_dir.mkdir()
    return SimpleNamespace(
        paper_dir=paper_dir,
        data_dir=paper_dir / ".paper-whip",
        excludes=["目录", "参考文献", "References"],
        asset_extensions=["png", ".xlsx"],
        debounce_seconds=0.1,
        tz=TZ,
    )


def test_day_baseline_statistics_diff_and_exact_copy(settings):
    nested = settings.paper_dir / "章节"
    nested.mkdir()
    draft = nested / "论文 贰.docx"
    save_draft(draft, "研究 study")
    (settings.paper_dir / "~$论文.docx").write_bytes(b"Word lock file")
    tracker = Tracker(settings)
    assert tracker.scan(datetime(2026, 12, 9, 8, tzinfo=TZ)) == 1
    baseline = tracker.day(DAY)
    assert baseline["diff"] == ""
    assert baseline["current"] == baseline["previous"]
    assert baseline["current"]["total"] == 12

    save_draft(draft, "新的研究 study design")
    original = draft.read_bytes()
    (nested / "图 1.PNG").write_bytes(PNG)
    assert tracker.scan(datetime(2026, 12, 9, 9, tzinfo=TZ)) == 1
    assert tracker.scan(datetime(2026, 12, 9, 10, tzinfo=TZ)) == 0
    data = tracker.day(DAY)
    assert data["files_changed"] == ["章节/论文 贰.docx"]
    assert data["assets_added"] == ["章节/图 1.PNG"]
    assert data["snapshots"] == 2
    assert data["last_snapshot"] == "2026-12-09T09:00:00+08:00"
    assert data["current"]["total"] - data["previous"]["total"] == 3
    assert data["current"]["tables"] == data["current"]["images"] == data["current"]["equations"] == 1
    assert [item["name"] for item in data["current"]["sections"]] == ["第一章 引言", "1.1 数据", "附录"]
    assert "+新的研究 study design" in data["diff"]
    assert "references" not in data["diff"]
    assert draft.read_bytes() == original
    saved = subprocess.check_output([
        "git", f"--git-dir={tracker.repo}", "show", "HEAD:source/章节/论文 贰.docx",
    ])
    assert saved == original


def test_cross_midnight_deletion_and_unreadable_file(settings):
    draft = settings.paper_dir / "draft.docx"
    asset = settings.paper_dir / "chart.png"
    save_draft(draft, "数据 result")
    asset.write_bytes(PNG)
    tracker = Tracker(settings)
    tracker.scan(datetime(2026, 12, 8, 23, 59, tzinfo=TZ))
    draft.write_bytes(b"partially saved")
    assert tracker.scan(datetime(2026, 12, 9, 0, 1, tzinfo=TZ)) == 0
    assert tracker.day(DAY)["current"]["total"] == 12
    draft.unlink()
    asset.unlink()
    assert tracker.scan(datetime(2026, 12, 9, 0, 5, tzinfo=TZ)) == 1
    data = tracker.day(DAY)
    assert data["previous"]["total"] == 12
    assert data["current"]["total"] == 0
    assert data["assets_removed"] == ["chart.png"]
    assert data["files_changed"] == ["draft.docx"]
    assert "-数据 result" in data["diff"]
    before, after = tracker.history(date(2026, 12, 8), DAY)
    assert before["current"]["total"] == after["previous"]["total"]
    assert after["diff"] == ""


def test_concurrent_scans_share_one_history(settings):
    save_draft(settings.paper_dir / "draft.docx", "进展 update")
    now = datetime(2026, 12, 9, 8, tzinfo=TZ)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda tracker: tracker.scan(now), [Tracker(settings), Tracker(settings)]))
    assert sorted(results) == [0, 1]
    assert Tracker(settings).day(DAY)["snapshots"] == 1


def test_first_selected_file_scan_skips_word_save_delay(settings, monkeypatch):
    settings.paper_file = settings.paper_dir / "初稿.docx"
    settings.debounce_seconds = 60
    tracker = Tracker(settings)
    scanned = Event()
    monkeypatch.setattr(tracker, "scan", scanned.set)
    tracker.start()
    try:
        assert scanned.wait(3)
        scanned.clear()
        tracker._wake.set()
        assert not scanned.wait(0.15)
    finally:
        tracker.stop()


@pytest.mark.parametrize("single_document", [False, True])
def test_watchdog_observes_word_style_replace(settings, single_document):
    draft = settings.paper_dir / "draft.docx"
    save_draft(draft, "报告 initial")
    if single_document:
        settings.paper_file = draft
    tracker = Tracker(settings)
    tracker.start()
    try:
        today = datetime.now(TZ).date()
        deadline = time.monotonic() + 8
        while tracker.last_document_snapshot() is None and time.monotonic() < deadline:
            time.sleep(0.1)
        assert tracker.day(today)["current"]["total"] == 12
        updated = settings.paper_dir / "~$draft.docx"
        save_draft(updated, "报告修改 new update")
        os.replace(updated, draft)
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            data = tracker.day(today, include_diff=False)
            if data["snapshots"] >= 2:
                break
            time.sleep(0.1)
        assert data["snapshots"] == 2
        assert data["current"]["total"] == 15
    finally:
        tracker.stop()


def test_single_document_ignores_neighbors_and_keeps_last_snapshot(settings):
    selected = settings.paper_dir / "正稿.docx"
    other = settings.paper_dir / "旧稿.docx"
    figure = settings.paper_dir / "图表.png"
    save_draft(selected, "数据 result")
    save_draft(other, "旧稿 draft")
    figure.write_bytes(PNG)
    legacy = Tracker(settings)
    legacy.scan(datetime(2026, 12, 8, 18, tzinfo=TZ))

    inactive = Tracker(Settings(paper_dir=settings.paper_dir, data_dir=settings.data_dir, single_document_only=True))
    assert inactive.scan() == 0
    assert inactive.last_document_snapshot() is None
    assert inactive.day(DAY)["current"]["total"] == 0

    config_file = settings.paper_dir / "app.yaml"
    config_file.write_text("paper_file: 正稿.docx\n", encoding="utf-8")
    config = load_settings(config_file)
    tracker = Tracker(config)
    assert config.paper_dir == settings.paper_dir
    assert config.single_document_only
    assert tracker.repo == config.document_data_dir / "git_history"
    assert tracker.repo != legacy.repo
    assert tracker.scan(datetime(2026, 12, 9, 8, tzinfo=TZ)) == 1
    first = tracker.day(DAY)
    assert first["current"] == first["previous"]
    assert {section["document"] for section in first["current"]["sections"]} == {selected.name}
    save_draft(other, "不会被统计 ignored update")
    figure.write_bytes(b"changed")
    assert not tracker._watched(other)
    assert not tracker._watched(figure)
    assert tracker.scan(datetime(2026, 12, 9, 9, tzinfo=TZ)) == 0
    selected.unlink()
    assert tracker.scan(datetime(2026, 12, 9, 10, tzinfo=TZ)) == 0
    assert tracker.day(DAY) == first
    assert legacy.day(DAY)["current"]["total"] == 24


def test_selected_file_can_be_temporarily_missing(settings):
    target = settings.paper_dir / "未到达的同步文件.docx"
    config = Settings(paper_file=target, data_dir=settings.data_dir)
    tracker = Tracker(config)
    assert tracker.scan(datetime(2026, 12, 9, 8, tzinfo=TZ)) == 0
    assert tracker.last_document_snapshot() is None
    save_draft(target, "数据 result")
    assert tracker.scan(datetime(2026, 12, 9, 9, tzinfo=TZ)) == 1
    current = tracker.day(DAY)
    assert current["current"] == current["previous"]


def test_scan_lock_does_not_block_snapshot_notes(settings):
    draft = settings.paper_dir / "draft.docx"
    save_draft(draft, "初始文本 initial")
    tracker = Tracker(settings)
    assert tracker.scan(datetime(2026, 12, 9, 8, tzinfo=TZ)) == 1
    oid = tracker.snapshots()["snapshots"][0]["oid"]

    with closing(sqlite3.connect(tracker.data_dir / "scan.sqlite3", timeout=1)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        assert tracker.snapshots()["snapshots"][0]["note"] == ""
        tracker.note_snapshot(oid, "备注")
        assert tracker.snapshots()["snapshots"][0]["note"] == "备注"
        lock.rollback()


def test_history_cache_reuses_same_head_and_invalidates_on_scan(settings, monkeypatch):
    draft = settings.paper_dir / "draft.docx"
    save_draft(draft, "研究 study")
    tracker = Tracker(settings)
    assert tracker.scan(datetime(2026, 12, 9, 8, tzinfo=TZ)) == 1
    first = tracker.history(DAY, DAY)
    assert first[0]["current"]["total"] == 12

    calls = []
    real_git = tracker._git

    def tracked_git(*args, **kwargs):
        calls.append(args)
        return real_git(*args, **kwargs)

    monkeypatch.setattr(tracker, "_git", tracked_git)
    cached = tracker.history(DAY, DAY)
    assert cached == first
    assert calls == []

    cached[0]["current"]["total"] = -1
    assert tracker.history(DAY, DAY)[0]["current"]["total"] == 12
    assert calls == []

    monkeypatch.setattr(tracker, "_git", real_git)
    save_draft(draft, "新的研究 study design")
    assert tracker.scan(datetime(2026, 12, 9, 9, tzinfo=TZ)) == 1
    updated = tracker.history(DAY, DAY)
    assert updated[0]["current"]["total"] == 15
