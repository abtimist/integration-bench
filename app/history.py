"""Append-only local run history. Store both immutable inputs and displayed output."""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from .runner import execute, expectations, validate_report

PAGE_SIZE = 12
SCHEMA_VERSION = 1
MAX_ID = 2**63 - 1
INDEX_BATCH = 128

# Drive the join from the sparse set of matching IDs, even when matches are rare.
FILTER_PAGE = """SELECT id,created,spec,report,parent FROM unexpected_runs
    CROSS JOIN runs ON id=run_id WHERE run_id <= ?
    ORDER BY run_id DESC LIMIT ?"""
ALL_PAGE = """SELECT id,created,spec,report,parent FROM runs
    WHERE id <= ? ORDER BY id DESC LIMIT ?"""


class RequestConflict(Exception):
    """A first-save key already belongs to a different scenario."""


class ArchiveError(Exception):
    """Preserve the original record for recovery from a known good backup."""


def decode_saved(spec_json: str, report_json: str) -> tuple[dict, dict]:
    try:
        spec, report = json.loads(spec_json), json.loads(report_json)
        version = spec["version"]
        if not isinstance(version, int):
            raise TypeError
        if version == 1:
            if not (
                isinstance(spec["request"], dict)
                and isinstance(spec["baseline"], dict)
                and isinstance(spec["deadline_ms"], int)
            ):
                raise ValueError
            validate_report(report, spec["scenario"]["id"])
        else:
            validate_report(report, report["scenario"])
        # Preserve archived field order and optional fields for byte-stable downloads.
        return spec, report
    except (KeyError, TypeError, ValueError, RecursionError) as exc:
        raise ArchiveError() from exc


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
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    "Newer history format. Use a compatible version of Integration Bench."
                )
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

            db.execute("""CREATE TABLE IF NOT EXISTS unexpected_runs (
                run_id INTEGER PRIMARY KEY REFERENCES runs(id)
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS filter_profile (
                id INTEGER PRIMARY KEY CHECK(id=1), targets TEXT NOT NULL,
                through_id INTEGER NOT NULL
            )""")
            db.execute("""CREATE TRIGGER IF NOT EXISTS refresh_changed_report
                AFTER UPDATE OF spec,report ON runs
                BEGIN DELETE FROM filter_profile; END""")
            if db.execute("SELECT 1 FROM runs LIMIT 1").fetchone():
                self._ensure_index(db)
            if version < SCHEMA_VERSION:
                db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @staticmethod
    def _ensure_index(db: sqlite3.Connection) -> None:
        """Only upgrades, imports and changed fixture targets require a backfill."""
        targets = json.dumps(
            {key: value.model_dump() for key, value in expectations().items()},
            sort_keys=True,
        )
        cached = db.execute(
            "SELECT targets,through_id FROM filter_profile WHERE id=1"
        ).fetchone()
        newest = db.execute("SELECT coalesce(max(id),0) FROM runs").fetchone()[0]
        if cached == (targets, newest):
            return
        if not db.in_transaction:
            db.execute("BEGIN IMMEDIATE")
            return History._ensure_index(db)
        if cached is None or cached[0] != targets or cached[1] > newest:
            db.execute("DELETE FROM unexpected_runs")
            cursor = 0
        else:
            cursor = cached[1]
        while cursor < newest:
            batch = db.execute(
                "SELECT id,spec,report FROM runs WHERE id>? ORDER BY id LIMIT ?",
                (cursor, INDEX_BATCH),
            ).fetchall()
            matches = []
            for cursor, spec, payload in batch:
                try:
                    _, report = decode_saved(spec, payload)
                except ArchiveError:
                    continue
                if classify_failure(report)[0] == "unexpected":
                    matches.append((cursor,))
            db.executemany("INSERT INTO unexpected_runs VALUES (?)", matches)
        db.execute(
            "INSERT OR REPLACE INTO filter_profile VALUES (1,?,?)", (targets, newest)
        )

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
            db.execute("BEGIN IMMEDIATE")
            if request_id is not None:
                saved = self._previous(db, parent, request_id, spec["scenario"]["id"])
                if saved is not None:
                    return saved
            self._ensure_index(db)
            created = datetime.now(UTC).isoformat()
            cursor = db.execute(
                "INSERT INTO runs (created,spec,report,parent) VALUES (?,?,?,?)",
                (created, json.dumps(spec), json.dumps(report), parent),
            )
            if classify_failure(report)[0] == "unexpected":
                db.execute(
                    "INSERT INTO unexpected_runs VALUES (?)", (cursor.lastrowid,)
                )
            db.execute(
                "UPDATE filter_profile SET through_id=? WHERE id=1", (cursor.lastrowid,)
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
                """SELECT id,created,spec,report FROM runs JOIN save_requests ON id=run_id
                   WHERE request_id=?""",
                (request_id,),
            ).fetchone()
        else:
            row = db.execute(
                """SELECT id,created,spec,report FROM runs JOIN rerun_requests ON id=child
                   WHERE rerun_requests.parent=? AND request_id=?""",
                (parent, request_id),
            ).fetchone()
        if row is None:
            return None
        run_id, created, spec, payload = row
        _, report = decode_saved(spec, payload)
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
        snapshot, result = decode_saved(spec, report)
        return snapshot, {
            **result,
            "id": run_id,
            "created": created,
            "parent": parent,
        }

    def page(self, before: int | None, unexpected_only: bool = False) -> dict:
        with closing(sqlite3.connect(self.path)) as db, db:
            if unexpected_only:
                self._ensure_index(db)
            rows = db.execute(
                FILTER_PAGE if unexpected_only else ALL_PAGE,
                (before - 1 if before is not None else MAX_ID, PAGE_SIZE + 1),
            ).fetchall()
        items = []
        for run_id, created, spec, payload, parent in rows[:PAGE_SIZE]:
            try:
                _, report = decode_saved(spec, payload)
            except ArchiveError:
                items.append({"id": run_id, "unavailable": True})
                continue
            failure, difference = classify_failure(report)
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
        return {"items": items, "more": len(rows) > PAGE_SIZE}
