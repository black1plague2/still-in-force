"""Add up what the GPU jobs have cost, from the list of runs Cloud Run gives us."""
import json
import sys
from datetime import datetime, timezone


def cost(runs: list[dict], rate: float, now: datetime) -> float:
    when = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
    hours = 0.0
    for r in runs:
        s = r.get("status") or {}
        start = s.get("startTime") or (r.get("metadata") or {}).get("creationTimestamp")
        if start:
            hours += max(0.0, ((when(s["completionTime"]) if s.get("completionTime") else now) - when(start)).total_seconds()) / 3600
    return round(hours * rate, 2)


def running(runs: list[dict]) -> bool:
    return any(not (r.get("status") or {}).get("completionTime") for r in runs)


if __name__ == "__main__":
    runs = json.load(sys.stdin) or []
    if "alone" in sys.argv and running(runs):
        sys.exit("A GPU job is still running, so no second one was started.")
    print(cost(runs, float(sys.argv[1]), datetime.now(timezone.utc)))
