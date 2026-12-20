"""In-process policy checks using local app and development port metadata."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

APP = "http://127.0.0.1:8000"
DEV = "http://127.0.0.1:5173"
SELECTION = {"scenario": "rate-limit"}


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": APP},
        {"Sec-Fetch-Site": "same-origin"},
        {"Origin": APP, "Sec-Fetch-Site": "same-origin"},
    ],
)
def test_save_and_rerun_from_local_client(tmp_path, headers):
    with TestClient(create_app(tmp_path / "runs.db"), base_url=APP) as client:
        saved = client.post("/api/runs", json=SELECTION, headers=headers)
        assert saved.status_code == 201
        child = client.post("/api/runs/1/rerun", headers=headers)
        assert child.status_code == 201
        assert child.json()["parent"] == saved.json()["id"]


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": DEV},
        {"Sec-Fetch-Site": "same-site"},
        {"Origin": DEV, "Sec-Fetch-Site": "same-site"},
    ],
)
def test_different_browser_origin_cannot_append_history(tmp_path, headers):
    with TestClient(create_app(tmp_path / "runs.db"), base_url=APP) as client:
        assert client.post("/api/runs", json=SELECTION).status_code == 201
        export = client.get("/api/runs/1/evidence").content
        save = client.post("/api/runs", json=SELECTION, headers=headers)
        rerun = client.post("/api/runs/1/rerun", headers=headers)
        assert save.status_code == rerun.status_code == 403
        assert [r["id"] for r in client.get("/api/runs").json()["items"]] == [1]
        assert client.get("/api/runs/1/evidence").content == export
