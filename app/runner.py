"""Local protocol for the bundled Go executable. Simulation lives in internal/engine."""

import json
import subprocess
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from threading import Timer

from pydantic import BaseModel, Field, ValidationError

BINARY = Path(__file__).resolve().parents[1] / "bin" / "bench"
MAX_INPUT = 32 * 1024
MAX_OUTPUT = 128 * 1024
TIMEOUT_SECONDS = 3


class EngineError(RuntimeError):
    """An infrastructure fault. Never record one as a workflow verdict."""


class Step(BaseModel):
    name: str
    kind: str
    detail: str
    at: int
    headers: dict[str, str]
    body: dict
    failed: bool | None = None


class Check(BaseModel):
    name: str
    actual: str
    expected: str
    passed: bool


class Result(BaseModel):
    title: str
    diagnosis: str
    passed: bool
    duration: int
    steps: list[Step] = Field(min_length=1)
    focus: int = Field(ge=0)
    checks: list[Check] = Field(min_length=1)


class Report(BaseModel):
    scenario: str
    name: str
    group: str
    path: str
    result: Result
    baseline: Result


class Expectation(BaseModel):
    failure: str
    duration_ms: int
    event: str


def _invoke(spec: dict | None = None, *, check: bool = False):
    # Only literal operations reach argv. A snapshot always travels on stdin.
    mode = "replay" if spec is not None else ("check" if check else "catalog")
    payload = b"" if spec is None else json.dumps(spec, ensure_ascii=False).encode()
    if len(payload) > MAX_INPUT:
        raise EngineError("Snapshot too large")
    try:
        with subprocess.Popen(
            [BINARY, mode],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as proc:
            # Cover a stalled write, read or exit. Read one extra byte to detect overflow.
            timer = Timer(TIMEOUT_SECONDS, proc.kill)
            timer.start()
            try:
                with proc.stdin:
                    proc.stdin.write(payload)
                data = proc.stdout.read(MAX_OUTPUT + 1)
                if len(data) > MAX_OUTPUT:
                    raise EngineError("Engine output too large")
                code = proc.wait()
                # check still emits the independent targets on fixture drift.
                if code != 0 and not (mode == "check" and code == 1):
                    raise EngineError("Engine failed or timed out")
            finally:
                timer.cancel()
                if proc.poll() is None:
                    proc.kill()
        return json.loads(data)
    except (OSError, ValueError, RecursionError) as exc:
        raise EngineError("Engine unavailable or unreadable") from exc


@lru_cache(maxsize=1)
def catalog() -> dict[str, dict]:
    specs = _invoke()
    try:
        indexed = {s["scenario"]["id"]: s for s in specs}
        if "rate-limit" not in indexed or len(indexed) != len(specs):
            raise EngineError("Incomplete catalog")
        for spec in specs:
            if spec["version"] != 1 or not spec["request"]["path"]:
                raise EngineError("Unsupported catalog")
            if not all(
                isinstance(spec["scenario"][k], str) for k in ("name", "description")
            ):
                raise EngineError("Invalid scenario")
        return indexed
    except (KeyError, TypeError) as exc:
        raise EngineError("Invalid catalog") from exc


def snapshot(scenario_id: str) -> dict:
    return deepcopy(catalog()[scenario_id])


@lru_cache(maxsize=1)
def expectations() -> dict[str, Expectation]:
    rows = _invoke(check=True)
    try:
        targets = {
            row["scenario"]: Expectation.model_validate(row["expected"], strict=True)
            for row in rows
        }
        if len(targets) != len(rows) or targets.keys() != catalog().keys():
            raise EngineError("Incomplete fixture expectations")
        return targets
    except (KeyError, TypeError, ValidationError) as exc:
        raise EngineError("Invalid fixture expectations") from exc


def validate_report(payload: object, scenario: str) -> Report:
    """Check the same shape and selected steps on fresh and archived reports."""
    report = Report.model_validate(payload, strict=True)
    if report.scenario != scenario or any(
        r.focus >= len(r.steps) for r in (report.result, report.baseline)
    ):
        raise ValueError("Inconsistent report")
    return report


def execute(spec: dict) -> dict:
    try:
        report = validate_report(_invoke(spec), spec["scenario"]["id"])
    except (ValueError, KeyError, TypeError) as exc:
        raise EngineError("Invalid report") from exc
    return report.model_dump(exclude_unset=True)
