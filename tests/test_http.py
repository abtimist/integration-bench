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
