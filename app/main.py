import json
import os
import sqlite3
from collections import deque
from math import ceil
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import UUID4, BaseModel, ConfigDict

from .history import MAX_ID, ArchiveError, History, RequestConflict, classify_failure
from .runner import MAX_INPUT, EngineError, catalog, execute, snapshot

DIST = Path(__file__).resolve().parents[1] / "web" / "dist"
MAX_SELECTION_BYTES = 1024
WRITE_ATTEMPTS = 120
WINDOW_SECONDS = 60
RunId = Annotated[int, PathParam(gt=0, le=MAX_ID)]


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: str


async def check_write_origin(request: Request) -> None:
    """Check browser metadata on saves. Local API clients may omit both headers."""
    origins = request.headers.getlist("origin")
    sites = request.headers.getlist("sec-fetch-site")
    expected = f"{request.url.scheme}://{request.url.netloc.lower()}"
    if (origins and origins != [expected]) or (sites and sites != ["same-origin"]):
        raise HTTPException(403, "Save runs from the Integration Bench origin")


async def empty_rerun(request: Request) -> None:
    # Reruns always replay the archived input, never a second selection.
    async for chunk in request.stream():
        if chunk:
            raise HTTPException(422, "Rerun uses the saved input. Send an empty body.")


def create_app(database: Path) -> FastAPI:
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    history = History(database)
    attempts: deque[float] = deque()
    budget_lock = Lock()

    async def limit_saves() -> None:
        # One operator, one local process. Reads and exports stay available.
        with budget_lock:
            now = monotonic()
            while attempts and attempts[0] <= now - WINDOW_SECONDS:
                attempts.popleft()
            if len(attempts) >= WRITE_ATTEMPTS:
                wait = max(1, ceil(WINDOW_SECONDS - (now - attempts[0])))
                raise HTTPException(
                    429,
                    "Local save limit reached. Wait before retrying.",
                    headers={"Retry-After": str(wait)},
                )
            attempts.append(now)

    @api.middleware("http")
    async def response_policy(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(
            {
                "Content-Security-Policy": (
                    "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
                    "form-action 'none'; object-src 'none'"
                ),
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
            }
        )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @api.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        # A fixed message per input location avoids reflecting submitted values.
        messages = {
            "header": "Idempotency-Key must be a UUIDv4.",
            "path": "Use a positive run ID.",
            "query": "Check the run cursor and filter options.",
            "body": "Send a JSON object containing only the scenario ID under 'scenario'.",
        }
        source = exc.errors()[0]["loc"][0]
        return JSONResponse(
            status_code=422,
            content={"detail": messages.get(source, "Invalid request.")},
        )

    @api.exception_handler(ArchiveError)
    async def archive_failure(request: Request, exc: ArchiveError):
        return JSONResponse(
            status_code=409,
            content={
                "detail": "Saved run unreadable. Restore a checked backup in a separate volume."
            },
        )

    @api.exception_handler(sqlite3.Error)
    async def storage_failure(request: Request, exc: sqlite3.Error):
        return JSONResponse(
            status_code=503,
            content={
                "detail": "History storage unavailable. Check the local volume and try again."
            },
        )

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

    @api.post(
        "/api/runs",
        status_code=201,
        dependencies=[Depends(check_write_origin), Depends(limit_saves)],
        max_body_size=MAX_SELECTION_BYTES,
    )
    def run(
        selection: Selection,
        idempotency_key: Annotated[UUID4 | None, Header()] = None,
    ):
        if selection.scenario not in catalog():
            raise HTTPException(404, "Unknown scenario")
        try:
            return history.record(
                snapshot(selection.scenario),
                request_id=str(idempotency_key) if idempotency_key else None,
            )
        except RequestConflict as exc:
            raise HTTPException(
                409, "Save key already used for another scenario"
            ) from exc

    @api.get("/api/runs")
    def recent(
        before: Annotated[int | None, Query(gt=0, le=MAX_ID)] = None,
        unexpected_only: bool = False,
    ):
        return history.page(before, unexpected_only)

    def archived(run_id: int):
        saved = history.load(run_id)
        if saved is None:
            raise HTTPException(404, "Run not found")
        return saved

    @api.get("/api/runs/{run_id}")
    def inspect(run_id: RunId, with_context: bool = False):
        report = archived(run_id)[1]
        if with_context:
            return {"report": report, "difference": classify_failure(report)[1]}
        return report

    def replayable(run_id: int):
        spec, report = archived(run_id)
        if spec["version"] != 1:
            raise HTTPException(
                409, "This version of the runner cannot replay that snapshot"
            )
        return spec, report

    @api.get("/api/runs/{run_id}/evidence")
    def evidence(run_id: RunId):
        spec, report = replayable(run_id)
        # The first fields show the recorded checks. The snapshot travels with them.
        payload = json.dumps(
            {"evidence_version": 1, "report": report, "snapshot": spec},
            indent=2,
            ensure_ascii=False,
        ).encode()
        if len(payload) > MAX_INPUT:
            raise HTTPException(409, "This run exceeds the CLI replay limit")
        return Response(
            payload,
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="bench-run-{run_id}.json"',
                "Cache-Control": "no-store",
            },
        )

    @api.post(
        "/api/runs/{run_id}/rerun",
        status_code=201,
        dependencies=[
            Depends(check_write_origin),
            Depends(empty_rerun),
            Depends(limit_saves),
        ],
    )
    def rerun(
        run_id: RunId,
        idempotency_key: Annotated[UUID4 | None, Header()] = None,
    ):
        spec, _ = replayable(run_id)
        return history.record(
            spec, run_id, str(idempotency_key) if idempotency_key else None
        )

    if DIST.is_dir():
        api.mount("/", StaticFiles(directory=DIST, html=True))
    return api


app = create_app(Path(os.getenv("BENCH_DB", "data/bench.sqlite3")))
