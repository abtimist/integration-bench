"""Execute owned fixtures in process. The simulated clock never sleeps."""

import json
from http import HTTPStatus
from pathlib import Path

from .webhooks import deliver

CONTACT = {"name": "Avery Chen", "email": "avery@example.test"}
SCENARIOS = {
    s["id"]: s
    for s in json.loads(Path(__file__).with_name("scenarios.json").read_text())
}


def snapshot(scenario_id: str) -> dict:
    if "deliveries_ms" in SCENARIOS[scenario_id]:
        return {
            "version": 1,
            "scenario": SCENARIOS[scenario_id],
            "baseline": {"deliveries_ms": [42]},
            "request": {
                "method": "POST",
                "path": "/hooks/contacts",
                "body": {
                    "event_id": "evt_0081",
                    "type": "contact.created",
                    "contact": {"id": "ct_0142", **CONTACT},
                },
            },
            "deadline_ms": 500,
        }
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


def validate_body(expected: dict, actual: dict) -> dict:
    """Compare the flat, required string fields in our saved success response."""
    for field in expected:
        if field not in actual:
            actual_type = "missing"
        elif isinstance(actual[field], str):
            continue
        else:
            value = actual[field]
            actual_type = {
                int: "number",
                float: "number",
                bool: "boolean",
                type(None): "null",
                list: "array",
                dict: "object",
            }[type(value)]
        return check(
            "Response schema", f"$.{field} → string", f"$.{field} → {actual_type}"
        )
    return check("Response schema", "Valid", "Valid")


def sync(spec: dict, fixture: dict) -> dict:
    request = spec["request"]
    deadline = spec["deadline_ms"]
    elapsed = fixture["latency_ms"]
    request_step = {
        "name": "Request sent",
        "at": 0,
        "detail": f"{request['method']} {request['path']}",
        "kind": "Request",
        "headers": {"Content-Type": "application/json"},
        "body": request["body"],
    }
    if elapsed > deadline:
        # No response crossed the deadline. Stop the virtual clock here.
        return {
            "passed": False,
            "title": "Request timed out",
            "duration": deadline,
            "diagnosis": f"No response by {deadline} ms. The CRM would take {elapsed} ms, so the write outcome is unknown.",
            "checks": [
                check(
                    "Response time",
                    f"≤ {deadline} ms",
                    f"No reply by {deadline} ms",
                    False,
                )
            ],
            "focus": 1,
            "steps": [
                request_step,
                {
                    "name": "Deadline reached",
                    "at": deadline,
                    "detail": "No HTTP response",
                    "kind": "Timeout details",
                    "headers": {},
                    "failed": True,
                    "body": {
                        "deadline_ms": deadline,
                        "simulated_latency_ms": elapsed,
                        "response": None,
                    },
                },
            ],
        }
    response = mock_crm(request, fixture)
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
        schema = validate_body(spec["baseline"]["body"], response["body"])
        checks.append(schema)
        if schema["passed"]:
            title = "Contact created"
            diagnosis = (
                f"The CRM saved {request['body']['name']} as {response['body']['id']}."
            )
        else:
            title = "Response schema mismatch"
            diagnosis = f"The CRM returned {status_text(status)}. Expected {schema['expected']}, got {schema['actual']}."
    elif status == 401:
        title = "Session expired"
        diagnosis = f"Expected {status_text(expected)}, got {status_text(status)}. This fixture simulates an expired CRM session."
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
            request_step,
            {
                "name": "Response received",
                "at": elapsed,
                "detail": status_text(status),
                "kind": "Response",
                "headers": response["headers"],
                "body": response["body"],
                "failed": not all(c["passed"] for c in checks),
            },
        ],
    }


def execute(spec: dict) -> dict:
    run = webhook if "deliveries_ms" in spec["scenario"] else sync
    return {
        "scenario": spec["scenario"]["id"],
        "group": "Webhooks" if run is webhook else "CRM sync",
        "path": spec["request"]["path"],
        "name": spec["scenario"]["name"],
        "result": run(spec, spec["scenario"]),
        "baseline": run(spec, spec["baseline"]),
    }


def webhook(spec: dict, fixture: dict) -> dict:
    result = deliver(spec, fixture)
    first = fixture["deliveries_ms"][0]
    deadline = spec["deadline_ms"]
    writes = result.pop("writes")
    checks = [
        check("First delivery", f"≤ {deadline} ms", f"{first} ms", first <= deadline),
        check("Contact writes", "1", str(writes)),
    ]
    if writes != 1:
        title = "Unexpected write count"
        diagnosis = f"Expected one contact write for the event, got {writes}."
    elif first > deadline:
        title = "Delivery target missed"
        diagnosis = f"The event arrived {first - deadline} ms late. The receiver still acknowledged it and wrote the contact once."
    elif len(fixture["deliveries_ms"]) > 1:
        title = "Duplicate safely ignored"
        diagnosis = f"Event {spec['request']['body']['event_id']} arrived twice. The receiver recognized the same event ID and wrote the contact once."
    else:
        title = "Event processed"
        diagnosis = "The receiver wrote the contact once."
    return {
        **result,
        "passed": all(c["passed"] for c in checks),
        "title": title,
        "diagnosis": diagnosis,
        "checks": checks,
    }
