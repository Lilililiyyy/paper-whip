import sys

import pytest

from paper_whip import desktop_startup


@pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop launcher")
@pytest.mark.parametrize(("service_ready", "process_started"), [(False, False), (True, False), (False, True)])
def test_activitywatch_starts_only_when_needed(monkeypatch, tmp_path, service_ready, process_started):
    executable = tmp_path / "aw-qt.exe"
    launches = []
    monkeypatch.setattr(desktop_startup, "_local_status", lambda _: {"version": "test"} if service_ready else {})
    monkeypatch.setattr(desktop_startup, "_activitywatch_process_exists", lambda: process_started)
    monkeypatch.setattr(desktop_startup, "_activitywatch_executable", lambda: executable)
    monkeypatch.setattr(desktop_startup.subprocess, "Popen", lambda command, **_: launches.append(command))

    desktop_startup.start_activitywatch("http://127.0.0.1:15600")

    assert launches == ([] if service_ready or process_started else [[executable]])
