from datetime import datetime, timedelta

from docx import Document
import pytest

from paper_whip.activity import Activity, _Span
from paper_whip.config import Settings
from paper_whip.docx_tracker import Tracker
from paper_whip.llm import LanguageModel
from paper_whip.report import Reports


class SupervisionSample:
    def __init__(self, windows):
        self.windows = windows

    def intervals(self, start, end):
        return [(max(start, first), min(end, last)) for first, last in self.windows if first < end and start < last]


def recorded_activity(config, monkeypatch, spans):
    activity = Activity(config)
    requests = []

    def read(begin, end):
        requests.append((begin, end))
        return {"available": True, "browser_available": False}, {}

    monkeypatch.setattr(activity, "_read_streams", read)
    monkeypatch.setattr(activity, "_stream_names", lambda _streams: set())
    monkeypatch.setattr(activity, "_classified_spans", lambda *_: iter(spans))
    return activity, requests


def test_activity_clips_before_aggregation_and_splits_supervised_seconds_at_midnight(tmp_path, monkeypatch):
    config = Settings(paper_dir=tmp_path)
    midnight = datetime(2026, 12, 10, tzinfo=config.tz)

    def at(seconds):
        return midnight + timedelta(seconds=seconds)

    activity, requests = recorded_activity(config, monkeypatch, [
        _Span(at(-60), at(-25), "office", "Zotero.exe", "Office"),
        _Span(at(-25), at(-10), "slacking", "QQ.exe", "Chat"),
        _Span(at(-10), at(20), "writing", "Word.exe", "Paper"),
        _Span(at(20), at(50), "afk", "", ""),
    ])
    windows = [(at(-45), at(-15)), (at(-5), at(25))]
    result = activity.get(at(-60), at(60), intervals=windows)

    assert [(span["start"], span["end"]) for span in result["spans"]] == [
        (at(first).isoformat(), at(last).isoformat()) for first, last in [(-45, -25), (-25, -15), (-5, 20), (20, 25)]
    ]
    assert {entry["category"]: entry["seconds"] for entry in result["entries"]} == {
        "office": 20, "slacking": 10, "writing": 25,
    }
    assert sum(result["seconds"].values()) == 60
    days = activity.daily_totals(at(60), 3, intervals=windows)["days"]
    assert [day["supervised_seconds"] for day in days] == [0, 35, 25]
    assert [day["seconds"]["writing"] for day in days] == [0, 5, 20]
    assert [day["seconds"]["afk"] for day in days] == [0, 0, 5]
    assert activity.get(at(-60), at(60), intervals=[])["spans"] == []
    fetch_range = (windows[0][0], windows[-1][1])
    assert requests == [fetch_range, fetch_range]


def test_manual_summary_uses_requested_cutoff_and_midnight_archive_completes_day(tmp_path, monkeypatch):
    paper = tmp_path / "example.docx"
    config = Settings(paper_file=paper, data_dir=tmp_path / "state", reports_dir=tmp_path / "reports")
    start = datetime(2026, 12, 9, tzinfo=config.tz)
    next_day = start + timedelta(days=1)
    cutoff = start + timedelta(hours=14)
    tracker = Tracker(config)

    def save(text, at):
        document = Document()
        document.add_paragraph(text)
        document.save(paper)
        assert tracker.scan(now=at) == 1

    save("one", start - timedelta(hours=1))
    save("one two", start + timedelta(hours=13))
    save("one two three", start + timedelta(hours=16))
    activity, _ = recorded_activity(config, monkeypatch, [
        _Span(start, next_day + timedelta(hours=1), "office", "Zotero.exe", "Reference notes"),
    ])
    supervision = SupervisionSample([
        (cutoff - timedelta(minutes=30), cutoff + timedelta(minutes=30)),
        (next_day - timedelta(minutes=30), next_day + timedelta(minutes=30)),
    ])
    reports = Reports(config, tracker, activity, LanguageModel(config), supervision=supervision)

    assert reports.due(next_day - timedelta(seconds=1)) == []
    path = reports.generate(start.date(), now=cutoff, force=True, use_ai=False)
    draft = path.read_text(encoding="utf-8")
    assert "## 监督活动" in draft
    assert "监督时长 30.0 分钟" in draft
    assert "办公 30.0 分钟" in draft
    assert "今日净增 **+1**" in draft
    assert reports.due(next_day) == [start.date()]

    read = activity._read_streams
    monkeypatch.setattr(activity, "_read_streams",
                        lambda *_: ({"available": False, "browser_available": False}, None))
    with pytest.raises(RuntimeError, match="ActivityWatch 暂不可用"):
        reports.generate(start.date(), now=next_day, use_ai=False)
    assert reports.due(next_day) == [start.date()]
    assert path.read_text(encoding="utf-8") == draft

    monkeypatch.setattr(activity, "_read_streams", read)
    reports.generate(start.date(), now=next_day, use_ai=False)
    final = path.read_text(encoding="utf-8")
    assert "监督时长 90.0 分钟" in final
    assert "办公 90.0 分钟" in final
    assert "今日净增 **+2**" in final
    assert reports.due(next_day) == []
    assert reports.due(next_day + timedelta(days=1)) == [next_day.date()]
    reports.generate(start.date(), now=cutoff, force=True, use_ai=False)
    assert path.read_text(encoding="utf-8") == final
