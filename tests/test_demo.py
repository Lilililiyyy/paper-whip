"""Keep the public sample exercise in sync with the actual tracker and dashboard."""

from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
import shutil
from zipfile import ZipFile

from docx import Document
from fastapi.testclient import TestClient
from lxml import etree

from paper_whip.config import Settings
from paper_whip.web import create_app
from paper_whip.workspace import Workspace


DOCS = Path(__file__).resolve().parents[1] / "docs"
SAMPLE = DOCS / "example/paper-whip-demo.docx"


def test_sample_is_self_contained():
    with ZipFile(SAMPLE) as archive:
        for name in archive.namelist():
            assert "vbaproject" not in name.lower()
            if name.endswith(".rels"):
                assert all(link.get("TargetMode") != "External" for link in etree.fromstring(archive.read(name)))


def test_first_save_and_progress_as_described(tmp_path):
    manuscript = tmp_path / "练习副本.docx"
    shutil.copyfile(SAMPLE, manuscript)
    settings = Settings(paper_file=manuscript, data_dir=tmp_path / "data", reports_dir=tmp_path / "reports",
                        toast_enabled=False, single_document_only=True)
    workspace = Workspace(tmp_path / "config.yaml", settings)
    services = workspace.active()
    app = create_app(settings, services.tracker, services.reports, services.runtime, workspace=workspace)
    origin = {"Origin": "http://127.0.0.1"}
    with TestClient(app, base_url=origin["Origin"]) as client:
        assert client.post("/api/control/snapshot", headers=origin).is_success
        initial = client.get("/api/dashboard").json()
        assert [initial["stats"][key] for key in ("total", "images", "tables")] == [280, 1, 1]
        assert all(item["delta"] == 0 for item in initial["production"]["metrics"].values())
        assert not initial["status"]["supervision_enabled"]

        paragraph, = [line[2:] for line in (DOCS / "sample.md").read_text(encoding="utf-8").splitlines()
                      if line.startswith("> ")]
        doc = Document(manuscript)
        doc.add_paragraph(paragraph)
        doc.add_paragraph().add_run()._r.append(deepcopy(doc.inline_shapes[0]._inline.getparent()))
        doc.add_table(rows=2, cols=2)
        doc.save(manuscript)
        assert client.post("/api/control/snapshot", headers=origin).is_success

        deadline = (datetime.now(settings.tz).date() + timedelta(days=4)).isoformat()
        goals = dict(target_words=1780, target_images=6, target_tables=6, deadline=deadline)
        plan = dict(topic="公园可达性", paper_type="硕士学位论文", **goals,
                    chapters=[dict(title="公园可达性分析", **goals)])
        headers = {**origin, "X-Paper-Whip-Document": initial["document_id"]}
        result = client.put("/api/plan", headers=headers, json=plan)
        assert result.is_success, result.text
        production = client.get("/api/dashboard").json()["production"]
        assert [production["metrics"][name]["delta"] for name in ("words", "images", "tables")] == [120, 1, 1]
        assert production["today"] == 0.8
