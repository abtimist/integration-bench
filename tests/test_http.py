"""Small in-process checks using ordinary local fixture selections."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "runs.db")) as client:
        yield client


def test_local_response_policy(client):
    for url in ("/api/scenarios", "/api/runs", "/api/runs/1"):
        response = client.get(url)
        headers = response.headers
        assert headers["cache-control"] == "no-store"
        assert headers["referrer-policy"] == "no-referrer"
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"
        assert "default-src 'self'" in headers["content-security-policy"]
        assert "frame-ancestors 'none'" in headers["content-security-policy"]
        assert "access-control-allow-origin" not in headers


def test_selection_errors_omit_values_and_rerun_requires_no_body(client):
    selection = {"scenario": "healthy"}
    assert client.post("/api/runs", json=selection).status_code == 201
    original = client.get("/api/runs/1/evidence").content
    for response in (
        client.post("/api/runs", json={**selection, "note": "sample note"}),
        client.get("/api/runs", params={"before": "sample note"}),
        client.post("/api/runs/1/rerun", json={"scenario": "rate-limit"}),
    ):
        assert response.status_code == 422
        assert "sample note" not in response.text
        assert "rate-limit" not in response.text
        assert isinstance(response.json()["detail"], str)
    assert len(client.get("/api/runs").json()["items"]) == 1
    assert client.post("/api/runs/1/rerun").json()["parent"] == 1
    assert client.get("/api/runs/1/evidence").content == original


def test_write_limit_is_shared_but_never_changes_fixture_results(tmp_path, monkeypatch):
    from uuid import uuid4

    from app import main

    now = 10.0
    monkeypatch.setattr(main, "monotonic", lambda: now)
    monkeypatch.setattr(main, "WRITE_ATTEMPTS", 2)
    with TestClient(create_app(tmp_path / "budget.db")) as client:
        selection = {"scenario": "rate-limit"}
        saved = client.post("/api/runs", json=selection)
        assert saved.status_code == 201
        assert not saved.json()["result"]["passed"]
        original = client.get("/api/runs/1/evidence").content
        child = client.post("/api/runs/1/rerun")
        assert child.json()["parent"] == 1
        key = {"Idempotency-Key": str(uuid4())}
        now += main.WINDOW_SECONDS - 0.2
        paused = client.post("/api/runs", json=selection, headers=key)
        assert paused.status_code == 429
        assert paused.headers["retry-after"] == "1"
        assert "Local save limit" in paused.json()["detail"]
        assert len(client.get("/api/runs").json()["items"]) == 2
        assert client.get("/api/runs/1/evidence").content == original
        now += 0.2
        for _ in range(2):
            assert (
                client.post("/api/runs", json=selection, headers=key).json()["id"] == 3
            )
        assert client.post("/api/runs/1/rerun").status_code == 429
