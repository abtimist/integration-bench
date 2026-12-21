"""A damaged local archive must never hide the good runs around it."""

import json
import sqlite3
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.mark.parametrize(
    "damage", ["incomplete", "bad_focus", "missing_input", "truncated"]
)
def test_unreadable_entry_is_isolated(tmp_path, damage):
    path = tmp_path / "archive.db"
    client = TestClient(create_app(path))
    selection = {"scenario": "rate-limit"}
    headers = {"Idempotency-Key": str(uuid4())}
    client.post("/api/runs", json=selection)
    client.post("/api/runs", json=selection, headers=headers)
    client.post("/api/runs", json=selection)
    original = client.get("/api/runs/1/evidence").content
    with sqlite3.connect(path) as db:
        spec, report = map(
            json.loads,
            db.execute("SELECT spec, report FROM runs WHERE id=2").fetchone(),
        )
        if damage == "bad_focus":
            report["result"]["focus"] = len(report["result"]["steps"])
        elif damage == "incomplete":
            del report["baseline"]
        elif damage == "missing_input":
            del spec["scenario"]
        body = json.dumps(report)
        db.execute(
            "UPDATE runs SET spec=?,report=? WHERE id=2",
            (json.dumps(spec), body[:-1] if damage == "truncated" else body),
        )
    restarted = TestClient(create_app(path))
    page = restarted.get("/api/runs").json()
    assert [r["id"] for r in page["items"]] == [3, 2, 1]
    assert page["items"][1]["unavailable"] is True
    assert restarted.get("/api/runs?unexpected_only=true").json()["items"] == []
    for response in (
        restarted.get("/api/runs/2"),
        restarted.get("/api/runs/2/evidence"),
        restarted.post("/api/runs/2/rerun"),
        restarted.post("/api/runs", json=selection, headers=headers),
    ):
        assert response.status_code == 409
        assert "backup" in response.json()["detail"]
        assert str(path) not in response.text
    assert restarted.get("/api/runs/1/evidence").content == original
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM runs").fetchone() == (3,)


def test_storage_error_is_actionable_and_private(tmp_path, monkeypatch):
    client = TestClient(create_app(tmp_path / "test.db"))

    def unavailable(*args):
        raise sqlite3.OperationalError(str(tmp_path))

    monkeypatch.setattr(sqlite3, "connect", unavailable)
    for response in [
        client.get("/api/runs"),
        client.post("/api/runs", json={"scenario": "healthy"}),
    ]:
        assert response.status_code == 503
        assert "storage" in response.json()["detail"]
        assert str(tmp_path) not in response.text
