"""A retry represents one rerun, even with a lost response or overlapping requests."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import history
from app.main import create_app
from app.runner import EngineError


@pytest.fixture
def client(tmp_path):
    api = TestClient(create_app(tmp_path / "saved.db"))
    assert api.post("/api/runs", json={"scenario": "rate-limit"}).status_code == 201
    return api


def test_retry_recovers_saved_child_after_restart(client, tmp_path, monkeypatch):
    path = "/api/runs/1"
    original = client.get(path).content
    export = client.get(path + "/evidence").content
    headers = {"Idempotency-Key": str(uuid4())}
    child = client.post(path + "/rerun", headers=headers)
    assert child.status_code == 201 and child.json()["parent"] == 1
    assert (
        headers["Idempotency-Key"].encode()
        not in client.get("/api/runs/2/evidence").content
    )
    restarted = TestClient(create_app(tmp_path / "saved.db"))
    with monkeypatch.context() as patch:
        patch.setattr(history, "execute", lambda _: pytest.fail("already saved"))
        recovered = restarted.post(path + "/rerun", headers=headers)
        assert recovered.content == child.content
    assert restarted.get(path).content == original
    assert restarted.get(path + "/evidence").content == export

    # The key is scoped to one parent. New intents and legacy calls stay distinct.
    assert restarted.post("/api/runs/2/rerun", headers=headers).json()["parent"] == 2
    for expected, key in enumerate([{"Idempotency-Key": str(uuid4())}, {}, {}], 4):
        fresh = restarted.post(path + "/rerun", headers=key).json()
        assert fresh["id"] == expected and fresh["parent"] == 1


def test_retry_after_failed_attempt(client, monkeypatch):
    url = "/api/runs/1/rerun"
    assert client.post(url, headers={"Idempotency-Key": "invalid"}).status_code == 422
    headers = {"Idempotency-Key": str(uuid4())}

    def unavailable(_):
        raise EngineError()

    with monkeypatch.context() as patch:
        patch.setattr(history, "execute", unavailable)
        assert client.post(url, headers=headers).status_code == 503
    assert len(client.get("/api/runs").json()["items"]) == 1
    assert client.post(url, headers=headers).json()["id"] == 2
    assert client.post(url, headers=headers).json()["id"] == 2


def test_overlapping_retries_commit_once(client, monkeypatch):
    ready = Barrier(2, timeout=10)
    execute = history.execute
    headers = {"Idempotency-Key": str(uuid4())}

    def overlap(spec):
        result = execute(spec)
        ready.wait()
        return result

    monkeypatch.setattr(history, "execute", overlap)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(client.post, "/api/runs/1/rerun", headers=headers)
            for _ in range(2)
        ]
        a, b = [future.result() for future in futures]
    assert a.status_code == b.status_code == 201
    assert a.content == b.content
    assert a.json()["parent"] == 1
    assert [row["id"] for row in client.get("/api/runs").json()["items"]] == [2, 1]


def test_initial_save_retry_after_restart_and_new_intent(tmp_path):
    path = tmp_path / "save.db"
    api = TestClient(create_app(path))
    headers = {"Idempotency-Key": str(uuid4())}
    selection = {"scenario": "rate-limit"}
    saved = api.post("/api/runs", json=selection, headers=headers)
    assert saved.status_code == 201 and saved.json()["parent"] is None
    original = api.get("/api/runs/1/evidence").content
    restarted = TestClient(create_app(path))
    assert (
        restarted.post("/api/runs", json=selection, headers=headers).content
        == saved.content
    )
    conflict = restarted.post(
        "/api/runs", json={"scenario": "healthy"}, headers=headers
    )
    assert conflict.status_code == 409
    assert (
        restarted.post(
            "/api/runs", json=selection, headers={"Idempotency-Key": str(uuid4())}
        ).json()["id"]
        == 2
    )
    assert restarted.post("/api/runs", json=selection).json()["id"] == 3
    assert restarted.get("/api/runs/1/evidence").content == original


def test_overlapping_initial_saves_commit_once(tmp_path, monkeypatch):
    client = TestClient(create_app(tmp_path / "save.db"))
    ready = Barrier(2, timeout=10)
    execute = history.execute
    headers = {"Idempotency-Key": str(uuid4())}

    def overlap(spec):
        result = execute(spec)
        ready.wait()
        return result

    monkeypatch.setattr(history, "execute", overlap)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(
                client.post, "/api/runs", json={"scenario": "healthy"}, headers=headers
            )
            for _ in range(2)
        ]
        a, b = [future.result() for future in futures]
    assert a.status_code == b.status_code == 201
    assert a.content == b.content
    assert len(client.get("/api/runs").json()["items"]) == 1
