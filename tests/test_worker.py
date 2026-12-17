"""Protocol failures must not leave misleading run history."""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import runner
from app.main import create_app


@pytest.mark.parametrize(
    "behavior", ["missing", "timeout", "oversize", "broken", "incomplete", "exit"]
)
def test_worker_failure_returns_503(tmp_path, monkeypatch, behavior):
    client = TestClient(create_app(tmp_path / "db"))
    runner.catalog()
    worker = tmp_path / "test-worker"
    if behavior != "missing":
        # A local test double. The web API cannot set this path or mode.
        script = {
            "timeout": "import time; time.sleep(30)",
            "oversize": 'print("x"*200000)',
            "broken": 'print("invalid")',
            "incomplete": 'print("{}")',
            "exit": "raise SystemExit(2)",
        }[behavior]
        worker.write_text(f"#!{sys.executable}\n{script}\n")
        worker.chmod(0o700)
    monkeypatch.setattr(runner, "BINARY", worker)
    monkeypatch.setattr(runner, "TIMEOUT_SECONDS", 0.4)
    response = client.post("/api/runs", json={"scenario": "healthy"})
    assert response.status_code == 503
    assert response.json() == {"detail": "Scenario engine unavailable"}
    assert client.get("/api/runs").json()["items"] == []


def test_large_input_rejected_before_launch(monkeypatch):
    monkeypatch.setattr(runner, "BINARY", Path("/unused"))
    with pytest.raises(runner.EngineError, match="Snapshot too large"):
        runner.execute({"data": "x" * runner.MAX_INPUT})


def test_cli_and_browser_api_have_identical_reports(tmp_path):
    import json
    import subprocess

    client = TestClient(create_app(tmp_path / "db"))
    items = client.get("/api/scenarios").json()["scenarios"]
    assert len(items) == 7
    for item in items:
        scenario = item["id"]
        direct = json.loads(
            subprocess.check_output([runner.BINARY, "run", scenario], timeout=3)
        )
        saved = client.post("/api/runs", json={"scenario": scenario}).json()
        assert direct == {key: saved[key] for key in direct}
