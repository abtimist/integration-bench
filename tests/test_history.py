"""A fixed history built entirely from the local Go fixtures."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.history import History
from app.runner import snapshot

# #180 starts the sixteenth unfiltered page. #179 shares its timestamp.
UNEXPECTED = [180, 179, 168, 154, 145, 136, 122, 111, 98, 82, 71, 59, 47, 36, 21, 9, 1]


def populate(path: Path) -> None:
    if path.exists():
        raise FileExistsError(path)
    store = History(path)
    start = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
    cycle = (
        "healthy",
        "duplicate",
        "rate-limit",
        "expired-auth",
        "healthy",
        "delayed",
        "timeout",
        "invalid-schema",
        "rate-limit",
        "duplicate",
    )
    with patch("app.history.datetime") as clock:
        for n in range(1, 361):
            clock.now.return_value = start + timedelta(minutes=(n - 1) // 2)
            spec = snapshot(cycle[n % len(cycle)])
            if n in UNEXPECTED:
                if n == 168:
                    spec = snapshot("rate-limit")
                    spec["scenario"]["latency_ms"] = 85
                elif n % 2 == 0:
                    spec = snapshot("rate-limit")
                    spec["scenario"].update(
                        status=401,
                        headers={},
                        body=snapshot("expired-auth")["scenario"]["body"],
                    )
                else:
                    spec = snapshot("healthy")
                    spec["scenario"].update(
                        status=429,
                        headers={"Retry-After": "30"},
                        body=snapshot("rate-limit")["scenario"]["body"],
                    )
            elif n == 350:
                # An unexpected success never qualifies as a workflow failure.
                spec = snapshot("rate-limit")
                spec["scenario"].update(
                    status=201, headers={}, body=spec["baseline"]["body"]
                )
            saved = store.record(spec)
            assert saved["id"] == n


def test_find_newest_unexpected_failure(tmp_path):
    from app.main import create_app

    path = tmp_path / "history.db"
    populate(path)
    client = TestClient(create_app(path))
    original = client.get("/api/runs/180/evidence").content

    def pages(unexpected_only):
        params = {"unexpected_only": unexpected_only}
        found = []
        while True:
            response = client.get("/api/runs", params=params)
            assert response.status_code == 200
            page = response.json()
            found.extend(page["items"])
            if not page["more"]:
                return found
            assert len(page["items"]) == 12
            cursor = page["items"][-1]["id"]
            assert cursor < params.get("before", 361)
            params["before"] = cursor

    runs = pages(False)
    assert [r["id"] for r in runs] == list(range(360, 0, -1))
    assert sum(r["failure"] == "expected" for r in runs[:180]) == 108
    assert all(r["failure"] is None for r in runs if r["passed"])
    assert runs[10]["id"] == 350 and runs[10]["passed"]
    assert [r["id"] for r in runs if r["failure"] == "unexpected"] == UNEXPECTED

    failures = pages(True)
    assert [r["id"] for r in failures] == UNEXPECTED
    assert failures == [r for r in runs if r["failure"] == "unexpected"]
    target, tied, slower = failures[:3]
    assert target["created"] == tied["created"] == "2026-01-01T10:29:00+00:00"
    assert target["name"] == "Rate limited"
    assert target["title"] == "Session expired"
    assert (
        target["difference"]
        == "Expected 429 Too Many Requests, observed 401 Unauthorized."
    )
    assert client.get("/api/runs/180?with_context=true").json() == {
        "report": client.get("/api/runs/180").json(),
        "difference": target["difference"],
    }
    assert tied["difference"] == "Expected 201 Created, observed 429 Too Many Requests."
    assert slower["difference"] == "Expected 84 ms, observed 85 ms."
    assert client.get("/api/runs/180/evidence").content == original

    # A newer append cannot shift a cursor, including one inside a timestamp tie.
    replay = client.post("/api/runs/180/rerun").json()
    assert replay["id"] == 361 and replay["parent"] == 180
    url = "/api/runs?unexpected_only=true"
    assert client.get(url).json()["items"][0]["id"] == 361
    assert client.get(url + "&before=180").json()["items"][0]["id"] == 179
    # An exactly full final page must not offer another load.
    assert client.get(url + "&before=145").json() == {
        "items": failures[-12:],
        "more": False,
    }
    assert client.get(url + "&before=1").json() == {"items": [], "more": False}
    assert client.get("/api/runs?unexpected_only=maybe").status_code == 422
    assert client.get(url + "&before=0").status_code == 422
    assert client.get("/api/runs/180/evidence").content == original


def test_sparse_filter_decodes_only_displayed_rows(tmp_path):
    from app import history

    path = tmp_path / "sparse.db"
    store = History(path)
    spec = snapshot("rate-limit")
    spec["scenario"]["latency_ms"] += 1
    store.record(spec)
    for _ in range(40):
        store.record(snapshot("rate-limit"))
    with patch("app.history.decode_saved", wraps=history.decode_saved) as decode:
        page = History(path).page(None, True)
        assert [item["id"] for item in page["items"]] == [1]
        assert not page["more"]
        assert decode.call_count == 1


def test_upgrade_preserves_archive_and_indexes_old_mismatch(tmp_path):
    import json
    import sqlite3
    from contextlib import closing

    from app.history import FILTER_PAGE, SCHEMA_VERSION
    from app.runner import execute

    path = tmp_path / "v0.db"
    spec = snapshot("rate-limit")
    spec["scenario"]["latency_ms"] += 1
    old = ("2026-01-01T00:00:00+00:00", json.dumps(spec), json.dumps(execute(spec)))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE runs (id INTEGER PRIMARY KEY, created TEXT NOT NULL, spec TEXT NOT NULL, report TEXT NOT NULL, parent INTEGER REFERENCES runs(id))"
        )
        db.execute("INSERT INTO runs (created,spec,report) VALUES (?,?,?)", old)

    store = History(path)
    assert store.page(None, True)["items"][0]["id"] == 1
    assert store.record(snapshot("healthy"))["id"] == 2
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (SCHEMA_VERSION,)
        assert (
            db.execute("SELECT created,spec,report FROM runs WHERE id=1").fetchone()
            == old
        )
        plan = db.execute("EXPLAIN QUERY PLAN " + FILTER_PAGE, (10, 13)).fetchall()
        assert any(
            "SEARCH unexpected_runs USING INTEGER PRIMARY KEY" in line[-1]
            for line in plan
        )
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_newer_schema_is_left_alone(tmp_path):
    import sqlite3
    from contextlib import closing

    import pytest

    path = tmp_path / "future.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA user_version = 99")
    with pytest.raises(RuntimeError, match="Newer history"):
        History(path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (99,)
        assert not db.execute("SELECT name FROM sqlite_master").fetchall()
