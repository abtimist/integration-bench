"""A fresh receiver per run. Delivery offsets are measured from event creation."""

from dataclasses import dataclass, field


@dataclass
class Receiver:
    seen: set[str] = field(default_factory=set)
    writes: list[dict] = field(default_factory=list)

    def receive(self, event: dict) -> dict:
        key = event["event_id"]
        duplicate = key in self.seen
        if not duplicate:
            self.writes.append(event["contact"])
            self.seen.add(key)
        return {
            "event_id": key,
            "status": 200,
            "action": "duplicate_ignored" if duplicate else "applied",
            "writes": len(self.writes),
        }


def deliver(spec: dict, fixture: dict) -> dict:
    event = spec["request"]["body"]
    steps = [
        {
            "name": "Event emitted",
            "at": 0,
            "detail": event["type"],
            "kind": "Event",
            "headers": {"Content-Type": "application/json"},
            "body": event,
        }
    ]
    receiver = Receiver()
    offsets = fixture["deliveries_ms"]
    for index, at in enumerate(offsets, start=1):
        receipt = receiver.receive(event)
        applied = receipt["action"] == "applied"
        steps.append(
            {
                "name": f"Delivery {index}",
                "at": at,
                "detail": "200 · Applied" if applied else "200 · Duplicate ignored",
                "kind": "Processing details",
                "body": receipt,
                "headers": {},
                "failed": index == 1 and at > spec["deadline_ms"],
            }
        )
    return {
        "duration": offsets[-1],
        "steps": steps,
        "focus": len(steps) - 1,
        "writes": len(receiver.writes),
    }
