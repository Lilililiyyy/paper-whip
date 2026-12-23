import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest

from paper_whip.config import Settings
from paper_whip.updates import CURRENT_VERSION, LATEST_URL, PAGES
from paper_whip.web import create_app
from paper_whip.workspace import Workspace


ORIGIN = {"Origin": "http://127.0.0.1"}
AUTO = {"automatic": True}
MANUAL = {"automatic": False}


def create_client(workspace):
    services = workspace.active()
    app = create_app(services.config, services.tracker, services.reports, workspace=workspace)
    return TestClient(app, base_url=ORIGIN["Origin"])


@pytest.fixture
def updates(tmp_path, monkeypatch):
    config = Settings(paper_dir=tmp_path, data_dir=tmp_path / "data", reports_dir=tmp_path / "reports",
                      llm_api_key="synthetic-secret", aw_hostname="private-host")
    workspace = Workspace(tmp_path / "config.yaml", config)
    requests = []

    def respond(_transport, request):
        requests.append(request)
        return httpx.Response(200, json={"tag_name": "v0.10.2", "html_url": "https://example.org/unsafe"})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", respond)
    with create_client(workspace) as web:
        yield web, requests, workspace


def test_check_is_opt_in_and_only_reads_fixed_release_metadata(updates):
    web, requests, workspace = updates
    manifest = Path(__file__).parents[1] / "desktop/package.json"
    assert CURRENT_VERSION == json.loads(manifest.read_text(encoding="utf-8"))["version"]
    state = web.get("/api/updates").json()
    assert state == {"automatic": False, "current": CURRENT_VERSION, "available": False,
                     "attempted_on": None, "latest": None, "failed": False}
    assert web.post("/api/updates/check", json=MANUAL).status_code == 403
    assert web.put("/api/updates", json=AUTO).status_code == 403
    assert web.post("/api/updates/check", headers=ORIGIN, json=AUTO).json() == state
    assert not requests and not (workspace.base.data_dir / "updates.json").exists()
    response = web.post("/api/updates/check", headers=ORIGIN, json=MANUAL)
    assert response.is_success and response.json()["available"] and response.json()["latest"] == "0.10.2"
    assert not response.json()["automatic"] and "example.org" not in response.text
    request, = requests
    assert str(request.url) == LATEST_URL and request.method == "GET" and not request.content
    assert "authorization" not in request.headers and "cookie" not in request.headers
    assert all(value not in str(request.headers) for value in ("synthetic-secret", "private-host"))
    assert web.put("/api/updates", headers=ORIGIN, json=AUTO).json()["automatic"]
    assert web.post("/api/updates/check", headers=ORIGIN, json=AUTO).json()["available"]
    assert len(requests) == 1


def test_failed_automatic_check_is_persisted_across_restarts_and_can_be_retried_manually(updates, monkeypatch):
    web, requests, workspace = updates

    def offline(_transport, request):
        requests.append(request)
        raise httpx.ConnectError("private network error")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", offline)
    assert web.put("/api/updates", headers=ORIGIN, json=AUTO).is_success
    assert not requests
    result = web.post("/api/updates/check", headers=ORIGIN, json=AUTO).json()
    assert result["failed"] and result["attempted_on"] and len(requests) == 1
    with create_client(Workspace(workspace.path, workspace.base)) as restarted:
        assert restarted.get("/api/updates").json() == result
        assert restarted.post("/api/updates/check", headers=ORIGIN, json=AUTO).json() == result
        assert len(requests) == 1
        path = workspace.base.data_dir / "updates.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**data, "attempted_on": "2001-01-01"}), encoding="utf-8")
        assert restarted.post("/api/updates/check", headers=ORIGIN, json=AUTO).json() == result
        assert len(requests) == 2
        assert restarted.post("/api/updates/check", headers=ORIGIN, json=MANUAL).json() == result
        assert len(requests) == 3
        assert not restarted.put("/api/updates", headers=ORIGIN, json=MANUAL).json()["automatic"]
        path.write_text('{"automatic": "true"}', encoding="utf-8")
        assert not restarted.post("/api/updates/check", headers=ORIGIN, json=AUTO).json()["automatic"]
        assert len(requests) == 3


@pytest.mark.parametrize(("status", "data", "failed"), [
    (200, {"tag_name": CURRENT_VERSION}, False),
    (200, {"tag_name": "v0.2.2"}, False),
    (200, {"tag_name": "v1.0.0", "draft": True}, True),
    (200, {"tag_name": "v1.0.0", "prerelease": True}, True),
    (200, {"tag_name": "v1.0.0-rc.1"}, True),
    (200, {"tag_name": "v1.0.0/../file"}, True),
    (200, [], True),
    (302, {}, True),
    (403, {}, True),
])
def test_invalid_release_responses_and_older_versions_do_not_trigger_prompts(updates, monkeypatch, status, data, failed):
    web, requests, _ = updates

    def respond(_transport, request):
        requests.append(request)
        return httpx.Response(status, json=data, headers={"Location": "https://example.org/unsafe"})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", respond)
    result = web.post("/api/updates/check", headers=ORIGIN, json=MANUAL).json()
    assert result["failed"] is failed and not result["available"]
    assert len(requests) == 1


def test_open_never_accepts_a_url_and_requires_same_origin(updates, monkeypatch):
    web, requests, _ = updates
    opened = []
    monkeypatch.setattr("paper_whip.updates.os.startfile", opened.append, raising=False)
    assert web.post("/api/updates/open", json={"page": "releases"}).status_code == 403
    for changes in ({"page": "https://example.org"}, {"page": "feedback", "url": "file:///test"}):
        assert web.post("/api/updates/open", headers=ORIGIN, json=changes).status_code == 422
    assert not opened
    for page in ("releases", "feedback"):
        assert web.post("/api/updates/open", headers=ORIGIN, json={"page": page}).is_success
    assert opened == [PAGES["releases"], PAGES["feedback"]] and not requests


@pytest.mark.parametrize("proxy_error", [ImportError("socksio missing"), httpx.ProxyError("proxy down")])
def test_update_check_uses_system_proxy_and_falls_back_to_direct(updates, monkeypatch, proxy_error):
    web, requests, _ = updates
    seen_trust_env = []
    real_client = httpx.Client

    def client_factory(*args, **kwargs):
        trust_env = kwargs.get("trust_env")
        seen_trust_env.append(trust_env)
        if trust_env:
            raise proxy_error
        return real_client(*args, **kwargs)

    monkeypatch.setattr("paper_whip.updates.httpx.Client", client_factory)
    response = web.post("/api/updates/check", headers=ORIGIN, json=MANUAL)
    assert response.is_success and response.json()["available"] and response.json()["latest"] == "0.10.2"
    assert seen_trust_env == [True, False]
    request, = requests
    assert "authorization" not in request.headers and "cookie" not in request.headers


def test_update_check_logs_failures_without_secrets(updates, monkeypatch, caplog):
    web, _requests, _ = updates
    seen_trust_env = []
    real_client = httpx.Client

    def client_factory(*args, **kwargs):
        seen_trust_env.append(kwargs.get("trust_env"))
        return real_client(*args, **kwargs)

    def forbidden(_transport, request):
        return httpx.Response(403, json={"message": "synthetic-secret private-body"})

    monkeypatch.setattr("paper_whip.updates.httpx.Client", client_factory)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)
    caplog.set_level("WARNING", logger="paper_whip.updates")
    result = web.post("/api/updates/check", headers=ORIGIN, json=MANUAL).json()
    assert result["failed"] and seen_trust_env == [True]
    assert "HTTP 403" in caplog.text
    assert "synthetic-secret" not in caplog.text and "private-body" not in caplog.text

    def offline(_transport, request):
        raise httpx.ConnectError("synthetic-secret private-error")

    caplog.clear()
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", offline)
    result = web.post("/api/updates/check", headers=ORIGIN, json=MANUAL).json()
    assert result["failed"]
    assert "ConnectError" in caplog.text
    assert "synthetic-secret" not in caplog.text and "private-error" not in caplog.text
