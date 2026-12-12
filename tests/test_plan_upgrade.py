import io
import json

import httpx
import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from fastapi.testclient import TestClient
from openai import APIConnectionError, APITimeoutError

from paper_whip.config import Settings
from paper_whip.outline import extract_outline
from paper_whip.web import create_app
from paper_whip.workspace import Workspace, paper_key


ORIGIN = {"Origin": "http://127.0.0.1"}
DOCX = {**ORIGIN, "Content-Type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
PLAN_GOAL = {"topic": "实验规划", "paper_type": "中文期刊", "target_words": 100, "deadline": "2031-06-01"}


def as_bytes(document):
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def workspace_client(tmp_path, *, privacy_mode="diff"):
    target = tmp_path / "正在监测的论文.docx"
    manuscript = Document()
    manuscript.add_heading("正在监测的章节", level=1)
    manuscript.save(target)
    settings = Settings(paper_file=target, data_dir=tmp_path / "data", reports_dir=tmp_path / "reports",
                        privacy_mode=privacy_mode, llm_api_key="local-test-secret", llm_model="sample")
    workspace = Workspace(tmp_path / "config.yaml", settings)
    services = workspace.active()
    app = create_app(settings, services.tracker, services.reports, workspace=workspace)
    return TestClient(app, base_url="http://127.0.0.1"), workspace


def test_outline_import_preserves_chapters_and_nested_checklist(tmp_path, monkeypatch):
    outline = Document()
    outline.add_heading("目录", level=1)
    outline.add_heading("一、绪论", level=1)
    outline.add_heading("研究背景", level=2)
    outline.add_heading("补充引用", level=3)
    outline.add_paragraph("普通段落会留在 Word 里。")
    outline.add_paragraph("2．方法")
    outline.add_paragraph("2.1关键参数")
    outline.add_paragraph("2.1.1 例外样本")
    client, workspace = workspace_client(tmp_path)

    def unexpected_cloud_call(*_args):
        pytest.fail("导入 Word 预览不应调用云端模型")

    monkeypatch.setattr(workspace.active().model, "complete_plan", unexpected_cloud_call)
    with client:
        response = client.post("/api/plan/import", headers=DOCX, content=as_bytes(outline))
        assert response.status_code == 200, response.text
        chapters = response.json()["chapters"]
        assert [chapter["title"] for chapter in chapters] == ["一、绪论", "2．方法"]
        assert [chapter["match_terms"] for chapter in chapters] == [["绪论"], ["方法"]]
        assert chapters[0]["tasks"] == [
            {"title": "研究背景", "level": 2, "done": False},
            {"title": "补充引用", "level": 3, "done": False},
        ]
        assert [task["level"] for task in chapters[1]["tasks"]] == [2, 3]
        assert "普通段落" not in response.text
        assert workspace.active().config.paper_file == tmp_path / "正在监测的论文.docx"
        assert client.get("/api/plan").json() is None

        chapters[0]["tasks"][0]["done"] = True
        plan = {**PLAN_GOAL, "chapters": [{**chapter, "target_words": 50, "deadline": PLAN_GOAL["deadline"]}
                                         for chapter in chapters]}
        headers = {**ORIGIN, "X-Paper-Whip-Document": paper_key(workspace.active().config)}
        assert client.put("/api/plan", headers=headers, json=plan).status_code == 200
        assert client.get("/api/plan").json()["chapters"][0]["tasks"][0]["done"] is True


def test_word_list_fallback_and_docx_validation(tmp_path, monkeypatch):
    outline = Document()
    outline.add_paragraph("第一章", style="List Number")
    nested = outline.add_paragraph("二级任务", style="List Number")
    numbering = OxmlElement("w:numPr")
    level = OxmlElement("w:ilvl")
    level.set(qn("w:val"), "1")
    numbering.append(level)
    nested._p.get_or_add_pPr().append(numbering)
    preview = extract_outline(as_bytes(outline))
    assert preview.chapters[0].title == "第一章"
    assert preview.chapters[0].tasks[0].title == "二级任务"
    assert preview.warnings

    client, _ = workspace_client(tmp_path)
    with client:
        assert client.post("/api/plan/import", content=as_bytes(outline)).status_code == 403
        assert client.post("/api/plan/import", headers=DOCX, content=b"not word").status_code == 422
        monkeypatch.setattr("paper_whip.outline.MAX_OUTLINE_EXPANDED", 100)
        assert client.post("/api/plan/import", headers=DOCX, content=as_bytes(outline)).status_code == 422
        monkeypatch.setattr("paper_whip.web.MAX_OUTLINE_UPLOAD", 3)
        assert client.post("/api/plan/import", headers=DOCX, content=b"1234").status_code == 413


def test_ai_supplement_preserves_local_outline_and_uses_separate_timeout(tmp_path, monkeypatch):
    client, workspace = workspace_client(tmp_path, privacy_mode="metadata_only")
    model = workspace.active().model
    source = [{"title": "研究方法", "match_terms": ["Methods"],
               "tasks": [{"title": "既有子任务", "level": 3, "done": True}]},
              {"title": "结果", "target_words": 40, "deadline": None}]

    def reply(_system, payload, timeout):
        assert timeout == 90
        assert payload["chapters"][0]["title"] == "章节 1"
        assert not payload["chapters"][0]["tasks"]
        assert payload["chapters"][0]["task_count"] == 1
        assert payload["target_images"] == 0 and payload["target_tables"] is None
        suggestions = [{"id": 2, "target_words": 40, "target_images": 2, "target_tables": 3,
                        "deadline": "2031-05-20", "points": ["标记指标", "整理结果"]},
                       {"id": 1, "target_words": 60, "target_images": 0, "target_tables": 1,
                        "deadline": "2031-05-18", "points": ["准备材料", "形成方法"]}]
        return "补全草稿如下：\n```json\n" + json.dumps({"target_images": 2, "target_tables": 4, "chapters": suggestions}) + "\n```\n请确认。"

    monkeypatch.setattr(model, "_request", reply)
    headers = {**ORIGIN, "X-Paper-Whip-Document": paper_key(workspace.active().config)}
    with client:
        assert client.post("/api/plan/supplement", headers=ORIGIN, json={**PLAN_GOAL, "chapters": source}).status_code == 409
        result = client.post("/api/plan/supplement", headers=headers, json={**PLAN_GOAL, "target_images": 0, "chapters": source})
        assert result.status_code == 200, result.text
        plan = result.json()
        plans = plan["chapters"]
        assert plan["target_images"] == 0 and plan["target_tables"] == 4
        assert [plan["title"] for plan in plans] == ["研究方法", "结果"]
        assert [plan["target_words"] for plan in plans] == [60, 40]
        assert [chapter["target_images"] for chapter in plans] == [0, 0]
        assert [chapter["target_tables"] for chapter in plans] == [1, 3]
        assert plans[0]["match_terms"] == source[0]["match_terms"]
        assert plans[0]["tasks"] == source[0]["tasks"]
        assert plans[0]["points"] == ["准备材料", "形成方法"]
        assert client.get("/api/plan").json() is None


def test_ai_generation_proposes_media_and_accepts_legacy_responses(tmp_path, monkeypatch):
    client, workspace = workspace_client(tmp_path)
    chapters = [
        {"title": "方法", "target_words": 60, "deadline": "2031-05-18", "points": ["准备材料", "形成方法"]},
        {"title": "结果", "target_words": 40, "deadline": "2031-05-20", "points": ["标记指标", "整理结果"]},
    ]

    def reply(system, payload, operation):
        assert operation == "generate"
        assert "target_images" in system and "target_tables" in system
        if payload["target_images"] is not None:
            return json.dumps({"chapters": chapters})
        return json.dumps({"target_images": 3, "chapters": [
            {**chapters[0], "target_images": 2, "target_tables": 0},
            {**chapters[1], "target_images": 1, "target_tables": 2},
        ]})

    monkeypatch.setattr(workspace.active().model, "complete_plan", reply)
    with client:
        result = client.post("/api/plan/generate", headers=ORIGIN, json=PLAN_GOAL)
        assert result.status_code == 200, result.text
        plan = result.json()
        assert plan["target_images"] == 3 and plan["target_tables"] == 2
        assert [chapter["target_images"] for chapter in plan["chapters"]] == [2, 1]
        assert [chapter["target_tables"] for chapter in plan["chapters"]] == [0, 2]

        result = client.post("/api/plan/generate", headers=ORIGIN, json={**PLAN_GOAL, "target_images": 5})
        assert result.status_code == 200, result.text
        plan = result.json()
        assert plan["target_images"] == 5 and plan["target_tables"] == 0
        assert [chapter["target_images"] for chapter in plan["chapters"]] == [3, 2]


@pytest.mark.parametrize(("reply", "expected_code", "status"), [
    (APITimeoutError(request=httpx.Request("POST", "http://127.0.0.1")), "model_timeout", 504),
    (APIConnectionError(request=httpx.Request("POST", "http://127.0.0.1")), "model_connection", 502),
    ("", "model_empty", 502),
    ("这次没有返回 JSON", "invalid_model_json", 502),
    ('{"chapters": []}', "invalid_plan_schema", 502),
])
def test_ai_failures_are_distinguishable(tmp_path, monkeypatch, reply, expected_code, status):
    client, workspace = workspace_client(tmp_path)

    def upstream(_system, _payload, timeout):
        assert timeout == 90
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(workspace.active().model, "_request", upstream)
    with client:
        response = client.post("/api/plan/generate", headers=ORIGIN, json=PLAN_GOAL)
        assert response.status_code == status
        assert response.json()["code"] == expected_code
        assert "local-test-secret" not in response.text
