import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.runner import catalog as snapshots
from app.runner import execute, snapshot

LEGACY = json.loads(
    (
        Path(__file__).resolve().parents[1] / "internal/engine/testdata/v1.json"
    ).read_text()
)


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / "test.db"))


def test_sample_is_not_saved(tmp_path, client):
    catalog = client.get("/api/scenarios").json()
    assert [s["id"] for s in catalog["scenarios"]] == list(LEGACY)
    assert catalog["sample"] == execute(snapshot("rate-limit"))
    with sqlite3.connect(tmp_path / "test.db") as db:
        assert db.execute("SELECT count(*) FROM runs").fetchone() == (0,)


@pytest.mark.parametrize(
    "scenario, status, duration, failures",
    [
        ("healthy", "201 Created", 126, []),
        ("expired-auth", "401 Unauthorized", 52, ["HTTP status"]),
        ("invalid-schema", "201 Created", 118, ["Response schema"]),
        ("timeout", "No HTTP response", 1000, ["Response time"]),
        ("rate-limit", "429 Too Many Requests", 84, ["HTTP status"]),
    ],
)
def test_contract(client, scenario, status, duration, failures):
    response = client.post("/api/runs", json={"scenario": scenario})
    assert response.status_code == 201
    run = response.json()
    result = run["result"]
    assert result == execute(snapshot(scenario))["result"]
    assert result["passed"] is (not failures)
    assert result["duration"] == duration
    assert [c["name"] for c in result["checks"] if not c["passed"]] == failures
    assert result["steps"][1]["detail"] == status
    assert run["baseline"]["passed"]
    assert run["baseline"]["steps"][0] == result["steps"][0]
    assert run["baseline"]["steps"][1]["detail"] == "201 Created"
    if scenario == "rate-limit":
        assert result["steps"][1]["headers"]["Retry-After"] == "30"


def test_selection_only(client):
    assert client.post("/api/runs", json={"scenario": "missing"}).status_code == 404
    assert (
        client.post(
            "/api/runs", json={"scenario": "healthy", "url": "unused"}
        ).status_code
        == 422
    )


def test_deadline_boundary():
    spec = snapshot("healthy")
    for delay, passed in [(1000, True), (1001, False), (10**9, False)]:
        spec["scenario"] = dict(spec["scenario"], latency_ms=delay)
        result = execute(spec)["result"]
        assert result["duration"] == 1000
        assert result["passed"] is passed
        if not passed:
            assert result["steps"][-1]["body"]["response"] is None


@pytest.mark.parametrize(
    "payload, diagnostic",
    [
        ({"id": 142}, "$.id → number"),
        ({"id": "ct_0142"}, "$.name → missing"),
        ({"id": None}, "$.id → null"),
    ],
)
def test_schema_checks_success_body(payload, diagnostic):
    spec = snapshot("healthy")
    spec["scenario"] = dict(spec["scenario"], body=payload)
    result = execute(spec)["result"]
    assert result["checks"][-1]["actual"] == diagnostic
    assert result["steps"][-1]["failed"]


def test_expired_session_is_a_fixed_response(client):
    run = client.post("/api/runs", json={"scenario": "expired-auth"}).json()
    request, response = run["result"]["steps"]
    assert request["headers"] == {"Content-Type": "application/json"}
    assert response["body"]["error"] == "session_expired"
    assert response["detail"] == "401 Unauthorized"


def test_duplicate_is_idempotent(client):
    report = client.post("/api/runs", json={"scenario": "duplicate"}).json()
    result = report["result"]
    assert result["passed"] and report["baseline"]["passed"]
    event, first, second = result["steps"]
    assert [s["at"] for s in result["steps"]] == [0, 42, 180]
    assert (
        first["body"]["event_id"]
        == second["body"]["event_id"]
        == event["body"]["event_id"]
    )
    assert [step["body"]["action"] for step in (first, second)] == [
        "applied",
        "duplicate_ignored",
    ]
    assert first["body"]["writes"] == second["body"]["writes"] == 1
    assert report["baseline"]["steps"] == [event, first]


def test_delayed_delivery(client):
    report = client.post("/api/runs", json={"scenario": "delayed"}).json()
    assert report["baseline"]["passed"]
    result = report["result"]
    assert not result["passed"]
    assert result["duration"] == 1800
    assert result["steps"][1]["body"]["writes"] == 1
    assert [(c["name"], c["passed"]) for c in result["checks"]] == [
        ("First delivery", False),
        ("Contact writes", True),
    ]
    assert "1300 ms late" in result["diagnosis"]


@pytest.mark.parametrize("scenario", LEGACY)
def test_replay_reads_saved_inputs_after_restart(
    tmp_path, client, monkeypatch, scenario
):
    original = client.post("/api/runs", json={"scenario": scenario}).json()
    endpoint = f"/api/runs/{original['id']}"
    monkeypatch.setitem(snapshots(), scenario, {"id": scenario})
    monkeypatch.setitem(snapshots(), "healthy", {})
    restarted = TestClient(create_app(tmp_path / "test.db"))
    assert restarted.get(endpoint).json() == original
    replay = restarted.post(endpoint + "/rerun").json()
    assert replay["id"] != original["id"]
    assert replay["parent"] == original["id"]
    for field in ("result", "baseline", "name", "scenario"):
        assert replay[field] == original[field]
    assert restarted.get(endpoint).json() == original


def test_history_pagination(client):
    assert client.get("/api/runs").json() == {"items": [], "more": False}
    assert client.post("/api/runs/7/rerun").status_code == 404
    assert client.get("/api/runs/7").status_code == 404
    for _ in range(14):
        client.post("/api/runs", json={"scenario": "healthy"})
    page = client.get("/api/runs").json()
    assert page["more"]
    cursor = page["items"][-1]["id"]
    next_page = client.get(f"/api/runs?before={cursor}").json()
    assert not next_page["more"]
    assert [r["id"] for r in page["items"] + next_page["items"]] == list(
        range(14, 0, -1)
    )


@pytest.mark.parametrize("scenario", LEGACY)
def test_v1_history_before_go_migration(tmp_path, client, scenario):
    """Store the exact schema and JSON generated at 6d7e2e1, then use the public API."""
    example = LEGACY[scenario]
    with sqlite3.connect(tmp_path / "test.db") as db:
        db.execute(
            "INSERT INTO runs (created,spec,report) VALUES (?,?,?)",
            (
                "2026-01-01T00:00:00+00:00",
                json.dumps(example["spec"]),
                json.dumps(example["report"]),
            ),
        )
    original = client.get("/api/runs/1").json()
    response = client.post("/api/runs/1/rerun")
    assert response.status_code == 201
    replay = response.json()
    for key, expected in example["report"].items():
        assert original[key] == expected == replay[key]
    assert replay["parent"] == 1 and replay["id"] == 2
    assert client.get("/api/runs/1").json() == original
    fresh = client.post("/api/runs", json={"scenario": scenario}).json()
    for key in example["report"]:
        assert fresh[key] == original[key]


def test_version_rejection_is_not_a_workflow_failure(tmp_path, client):
    old = LEGACY["healthy"]
    with sqlite3.connect(tmp_path / "test.db") as db:
        db.execute(
            "INSERT INTO runs (created,spec,report) VALUES (?,?,?)",
            (
                "2026-01-01",
                json.dumps(dict(old["spec"], version=2)),
                json.dumps(old["report"]),
            ),
        )
    assert client.post("/api/runs/1/rerun").status_code == 409
    assert len(client.get("/api/runs").json()["items"]) == 1


@pytest.mark.parametrize("scenario", LEGACY)
def test_export_replays_archived_inputs(client, monkeypatch, scenario):
    import subprocess

    from app.runner import BINARY, MAX_INPUT

    original = client.post("/api/runs", json={"scenario": scenario}).json()
    monkeypatch.setitem(snapshots(), scenario, {})
    export = client.get("/api/runs/1/evidence")
    assert export.status_code == 200
    assert (
        export.headers["content-disposition"]
        == 'attachment; filename="bench-run-1.json"'
    )
    assert export.headers["content-type"] == "application/json"
    assert export.headers["cache-control"] == "no-store"
    assert len(export.content) <= MAX_INPUT
    assert export.json() == {
        "evidence_version": 1,
        "snapshot": LEGACY[scenario]["spec"],
        "report": original,
    }
    cli = json.loads(
        subprocess.check_output([BINARY, "replay"], input=export.content, timeout=3)
    )
    assert cli == LEGACY[scenario]["report"]
    verified = json.loads(
        subprocess.check_output([BINARY, "verify"], input=export.content, timeout=3)
    )
    assert verified == {
        "scenario": scenario,
        "group": original["group"],
        "path": original["path"],
        "matched": True,
        "workflow_passed": original["result"]["passed"],
        "baseline_passed": True,
        "checks": original["result"]["checks"],
    }
    assert client.get("/api/runs/1/evidence").content == export.content
    assert len(client.get("/api/runs").json()["items"]) == 1


def test_download_rerun_and_reject_unavailable_evidence(client, tmp_path):
    assert client.get("/api/runs/1/evidence").status_code == 404
    client.post("/api/runs", json={"scenario": "rate-limit"})
    rerun = client.post("/api/runs/1/rerun").json()
    report = client.get("/api/runs/2/evidence").json()["report"]
    assert report == rerun and report["parent"] == 1
    with sqlite3.connect(tmp_path / "test.db") as db:
        db.execute("UPDATE runs SET spec=? WHERE id=1", (json.dumps({"version": 2}),))
        db.execute(
            "UPDATE runs SET report=? WHERE id=2", (json.dumps({"name": "x" * 32768}),)
        )
    assert client.get("/api/runs/1/evidence").status_code == 409
    assert client.get("/api/runs/2/evidence").status_code == 409
