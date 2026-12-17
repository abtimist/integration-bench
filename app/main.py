import json
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from .runner import SCENARIOS, execute, snapshot

DIST = Path(__file__).resolve().parents[1] / "web" / "dist"


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: str


def create_app(database: Path) -> FastAPI:
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS runs (
            id INTEGER PRIMARY KEY, created TEXT NOT NULL,
            spec TEXT NOT NULL, report TEXT NOT NULL, parent INTEGER REFERENCES runs(id)
        )""")

    @api.get("/api/scenarios")
    def scenarios():
        return {
            "scenarios": [
                {
                    **{key: s[key] for key in ("id", "name", "description")},
                    "group": "Webhooks" if "deliveries_ms" in s else "CRM sync",
                    "path": snapshot(s["id"])["request"]["path"],
                }
                for s in SCENARIOS.values()
            ],
            "sample": execute(snapshot("rate-limit")),
        }

    @api.post("/api/runs", status_code=201)
    def run(selection: Selection):
        if selection.scenario not in SCENARIOS:
            raise HTTPException(404, "Unknown scenario")
        spec = snapshot(selection.scenario)
        report = execute(spec)
        created = datetime.now(UTC).isoformat()
        with closing(sqlite3.connect(database)) as db, db:
            cursor = db.execute(
                "INSERT INTO runs (created, spec, report) VALUES (?, ?, ?)",
                (created, json.dumps(spec), json.dumps(report)),
            )
            return {**report, "id": cursor.lastrowid, "created": created}

    if DIST.is_dir():
        api.mount("/", StaticFiles(directory=DIST, html=True))
    return api


app = create_app(Path(os.getenv("BENCH_DB", "data/bench.sqlite3")))
