"""Append-only local run history. Store both immutable inputs and displayed output."""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from .runner import execute, expectations

PAGE_SIZE = 12


class RequestConflict(Exception):
    """A first-save key already belongs to a different scenario."""


def classify_failure(report: dict) -> tuple[str | None, str | None]:
    """Compare a saved failure to current bench check targets without rerunning it."""
    result = report["result"]
    if result["passed"] or (want := expectations().get(report["scenario"])) is None:
        return None, None

    event = result["steps"][-1]["detail"]
    failed = ", ".join(c["name"] for c in result["checks"] if not c["passed"])
    if event != want.event:
        difference = f"Expected {want.event}, observed {event}."
    elif not want.failure:
        difference = f"Expected a pass, observed a failure on {failed}."
    elif failed != want.failure:
        difference = (
            f"Expected failure on {want.failure}, observed failure on {failed}."
        )
    elif result["duration"] != want.duration_ms:
        difference = (
            f"Expected {want.duration_ms} ms, observed {result['duration']} ms."
        )
    elif not report["baseline"]["passed"]:
        difference = "Expected a passing baseline, observed a failed baseline."
    else:
        return "expected", None
    return "unexpected", difference


class History:
    def __init__(self, database: Path):
        self.path = database
        database.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY, created TEXT NOT NULL,
                spec TEXT NOT NULL, report TEXT NOT NULL, parent INTEGER REFERENCES runs(id)
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS rerun_requests (
                parent INTEGER NOT NULL REFERENCES runs(id),
                request_id TEXT NOT NULL,
                child INTEGER NOT NULL UNIQUE REFERENCES runs(id),
                PRIMARY KEY (parent, request_id)
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS save_requests (
                request_id TEXT PRIMARY KEY NOT NULL,
                run_id INTEGER NOT NULL UNIQUE REFERENCES runs(id)
            )""")

    def record(
        self, spec: dict, parent: int | None = None, request_id: str | None = None
    ) -> dict:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            if request_id is not None:
                saved = self._previous(db, parent, request_id, spec["scenario"]["id"])
                if saved is not None:
                    return saved

            # Run the local simulation outside the write transaction. Racing
            # retries can both compute a result, but only one can append it.
            report = execute(spec)
            if request_id is not None:
                db.execute("BEGIN IMMEDIATE")
                saved = self._previous(db, parent, request_id, spec["scenario"]["id"])
                if saved is not None:
                    return saved
            created = datetime.now(UTC).isoformat()
            cursor = db.execute(
                "INSERT INTO runs (created,spec,report,parent) VALUES (?,?,?,?)",
                (created, json.dumps(spec), json.dumps(report), parent),
            )
            if request_id is not None and parent is None:
                db.execute(
                    "INSERT INTO save_requests (request_id,run_id) VALUES (?,?)",
                    (request_id, cursor.lastrowid),
                )
            elif request_id is not None:
                db.execute(
                    "INSERT INTO rerun_requests (parent,request_id,child) VALUES (?,?,?)",
                    (parent, request_id, cursor.lastrowid),
                )
        return {**report, "id": cursor.lastrowid, "created": created, "parent": parent}

    @staticmethod
    def _previous(
        db: sqlite3.Connection, parent: int | None, request_id: str, scenario: str
    ) -> dict | None:
        if parent is None:
            row = db.execute(
                """SELECT id,created,report FROM runs JOIN save_requests ON id=run_id
                   WHERE request_id=?""",
                (request_id,),
            ).fetchone()
        else:
            row = db.execute(
                """SELECT id,created,report FROM runs JOIN rerun_requests ON id=child
                   WHERE rerun_requests.parent=? AND request_id=?""",
                (parent, request_id),
            ).fetchone()
        if row is None:
            return None
        run_id, created, payload = row
        report = json.loads(payload)
        if report["scenario"] != scenario:
            raise RequestConflict()
        return {
            **report,
            "id": run_id,
            "created": created,
            "parent": parent,
        }

    def load(self, run_id: int) -> tuple[dict, dict] | None:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT created,spec,report,parent FROM runs WHERE id=?", (run_id,)
            ).fetchone()
        if row is None:
            return None
        created, spec, report, parent = row
        return json.loads(spec), {
            **json.loads(report),
            "id": run_id,
            "created": created,
            "parent": parent,
        }

    def page(self, before: int | None, unexpected_only: bool = False) -> dict:
        items = []
        with closing(sqlite3.connect(self.path)) as db:
            # Scan the ID cursor only to the next matching row beyond this page.
            rows = db.execute(
                """SELECT id,created,report,parent FROM runs
                   WHERE id < ? ORDER BY id DESC""",
                (before or 2**63 - 1,),
            )
            for run_id, created, payload, parent in rows:
                report = json.loads(payload)
                failure, difference = classify_failure(report)
                if unexpected_only and failure != "unexpected":
                    continue
                if len(items) == PAGE_SIZE:
                    return {"items": items, "more": True}
                items.append(
                    {
                        "id": run_id,
                        "created": created,
                        "name": report["name"],
                        "passed": report["result"]["passed"],
                        "title": report["result"]["title"],
                        "parent": parent,
                        "failure": failure,
                        "difference": difference,
                    }
                )
        return {"items": items, "more": False}
