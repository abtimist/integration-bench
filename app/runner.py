"""Execute owned fixtures in process. The simulated clock never sleeps."""

import json
from http import HTTPStatus
from pathlib import Path

CONTACT = {"name": "Avery Chen", "email": "avery@example.test"}
SCENARIOS = {
    s["id"]: s
    for s in json.loads(Path(__file__).with_name("scenarios.json").read_text())
}


def snapshot(scenario_id: str) -> dict:
    return {
        "version": 1,
        "scenario": SCENARIOS[scenario_id],
        "baseline": SCENARIOS["healthy"],
        "request": {"method": "POST", "path": "/v1/contacts", "body": CONTACT},
        "deadline_ms": 1000,
    }


def mock_crm(request: dict, fixture: dict) -> dict:
    """The only supported operation is creating one synthetic contact."""
    assert (request["method"], request["path"]) == ("POST", "/v1/contacts")
    return {
        "status": fixture["status"],
        "headers": {"Content-Type": "application/json", **fixture["headers"]},
        "body": fixture["body"],
    }


def check(name: str, expected: str, actual: str, passed: bool | None = None) -> dict:
    return {
        "name": name,
        "expected": expected,
        "actual": actual,
        "passed": expected == actual if passed is None else passed,
    }


def status_text(code: int) -> str:
    return f"{code} {HTTPStatus(code).phrase}"


def sync(spec: dict, fixture: dict) -> dict:
    request = spec["request"]
    response = mock_crm(request, fixture)
    elapsed = fixture["latency_ms"]
    expected = spec["baseline"]["status"]
    status = response["status"]
    checks = [
        check(
            "Response time",
            f"≤ {spec['deadline_ms']} ms",
            f"{elapsed} ms",
            elapsed <= spec["deadline_ms"],
        ),
        check("HTTP status", status_text(expected), status_text(status)),
    ]
    if status == expected:
        title = "Contact created"
        diagnosis = (
            f"The CRM saved {request['body']['name']} as {response['body']['id']}."
        )
    else:
        title = "Rate limit exceeded"
        diagnosis = f"Expected {expected} Created, got {status_text(status)}. Retry after {response['headers']['Retry-After']} seconds."
    return {
        "passed": all(c["passed"] for c in checks),
        "title": title,
        "diagnosis": diagnosis,
        "duration": elapsed,
        "checks": checks,
        "focus": 1,
        "steps": [
            {
                "name": "Request sent",
                "at": 0,
                "detail": f"{request['method']} {request['path']}",
                "kind": "Request",
                "headers": {"Content-Type": "application/json"},
                "body": request["body"],
            },
            {
                "name": "Response received",
                "at": elapsed,
                "detail": status_text(status),
                "kind": "Response",
                "headers": response["headers"],
                "body": response["body"],
                "failed": status != expected,
            },
        ],
    }


def execute(spec: dict) -> dict:
    return {
        "scenario": spec["scenario"]["id"],
        "name": spec["scenario"]["name"],
        "result": sync(spec, spec["scenario"]),
        "baseline": sync(spec, spec["baseline"]),
    }
