import os
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query
from fastapi import Path as PathParam
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from .history import History
from .runner import EngineError, catalog, execute, snapshot

DIST = Path(__file__).resolve().parents[1] / "web" / "dist"
RunId = Annotated[int, PathParam(gt=0, lt=2**63)]


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: str


def create_app(database: Path) -> FastAPI:
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    history = History(database)

    @api.exception_handler(EngineError)
    async def engine_failure(request, exc):
        return JSONResponse(
            status_code=503, content={"detail": "Scenario engine unavailable"}
        )

    @api.get("/api/scenarios")
    def scenarios():
        items = []
        for spec in catalog().values():
            profile = spec["scenario"]
            items.append(
                {
                    **{key: profile[key] for key in ("id", "name", "description")},
                    "group": "Webhooks" if "deliveries_ms" in profile else "CRM sync",
                    "path": spec["request"]["path"],
                }
            )
        return {"scenarios": items, "sample": execute(snapshot("rate-limit"))}

    @api.post("/api/runs", status_code=201)
    def run(selection: Selection):
        if selection.scenario not in catalog():
            raise HTTPException(404, "Unknown scenario")
        return history.record(snapshot(selection.scenario))

    @api.get("/api/runs")
    def recent(before: Annotated[int | None, Query(gt=0, lt=2**63)] = None):
        return history.page(before)

    def archived(run_id: int):
        saved = history.load(run_id)
        if saved is None:
            raise HTTPException(404, "Run not found")
        return saved

    @api.get("/api/runs/{run_id}")
    def inspect(run_id: RunId):
        return archived(run_id)[1]

    @api.post("/api/runs/{run_id}/rerun", status_code=201)
    def rerun(run_id: RunId):
        spec, _ = archived(run_id)
        if spec["version"] != 1:
            raise HTTPException(
                409, "This version of the runner cannot replay that snapshot"
            )
        return history.record(spec, run_id)

    if DIST.is_dir():
        api.mount("/", StaticFiles(directory=DIST, html=True))
    return api


app = create_app(Path(os.getenv("BENCH_DB", "data/bench.sqlite3")))
