"""Append-only local run history. Store both immutable inputs and displayed output."""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from .runner import execute

PAGE_SIZE = 12


class History:
    def __init__(self, database: Path):
        self.path = database
        database.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY, created TEXT NOT NULL,
                spec TEXT NOT NULL, report TEXT NOT NULL, parent INTEGER REFERENCES runs(id)
            )""")

    def record(self, spec: dict, parent: int | None = None) -> dict:
        report = execute(spec)
        created = datetime.now(UTC).isoformat()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            cursor = db.execute(
                "INSERT INTO runs (created,spec,report,parent) VALUES (?,?,?,?)",
                (created, json.dumps(spec), json.dumps(report), parent),
            )
        return {**report, "id": cursor.lastrowid, "created": created, "parent": parent}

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

    def page(self, before: int | None) -> dict:
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                """SELECT id,created,report,parent FROM runs
                           WHERE id < ? ORDER BY id DESC LIMIT ?""",
                (before or 2**63 - 1, PAGE_SIZE + 1),
            ).fetchall()
        items = []
        for run_id, created, payload, parent in rows[:PAGE_SIZE]:
            report = json.loads(payload)
            items.append(
                {
                    "id": run_id,
                    "created": created,
                    "name": report["name"],
                    "passed": report["result"]["passed"],
                    "title": report["result"]["title"],
                    "parent": parent,
                }
            )
        return {"items": items, "more": len(rows) > PAGE_SIZE}
