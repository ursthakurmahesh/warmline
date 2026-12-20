"""Nightly sweep: find households that have gone quiet and escalate them.

This module is the Lambda handler the EventBridge rule in template.yaml invokes
at 21:30 IST every night. It is also runnable by hand:

    python -m warmline.sweep
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from .scoring import silence_escalation
from .store import (
    ESCALATIONS,
    IST,
    list_households,
    latest_checkin,
    open_escalations,
    put_escalation,
)

THRESHOLD_DAYS = 3


def days_since(iso_ts: str | None) -> int:
    if not iso_ts:
        return 99
    try:
        then = datetime.fromisoformat(iso_ts)
    except ValueError:
        return 99
    if then.tzinfo is None:
        then = then.replace(tzinfo=IST)
    delta = datetime.now(IST) - then
    return max(0, delta.days)


def run_sweep(threshold_days: int = THRESHOLD_DAYS) -> dict[str, Any]:
    already = {e["household_id"] for e in open_escalations()}
    created: list[dict[str, Any]] = []
    for household in list_households():
        hid = household["household_id"]
        if hid in already:
            continue
        last = latest_checkin(hid)
        if last is None:
            record = {
                "household_id": hid,
                "escalation_id": f"ESC-{uuid.uuid4().hex[:10]}",
                "created_at": datetime.now(IST).isoformat(timespec="seconds"),
                "kind": "NEVER_CHECKED",
                "priority": "WATCH",
                "reason": "No check-in has ever been recorded for this household.",
                "questions": [
                    "Has anyone on the street actually met this person?",
                    "Who is going to do the first visit?",
                ],
                "status": "OPEN",
                "source": "eventbridge-nightly-sweep",
                "quiet_days": None,
                "household_name": household["name"],
            }
            created.append(put_escalation(record))
            continue
        quiet_days = days_since(last["created_at"])
        rule = silence_escalation(quiet_days, threshold_days)
        if not rule:
            continue
        record = {
            "household_id": hid,
            "escalation_id": f"ESC-{uuid.uuid4().hex[:10]}",
            "created_at": datetime.now(IST).isoformat(timespec="seconds"),
            "kind": rule["kind"],
            "priority": rule["priority"],
            "reason": rule["reason"],
            "questions": rule["questions"],
            "status": "OPEN",
            "source": "eventbridge-nightly-sweep",
            "quiet_days": quiet_days,
            "household_name": household["name"],
        }
        created.append(put_escalation(record))
    return {
        "swept_households": len(list_households()),
        "created": created,
        "table": ESCALATIONS,
        "trigger": "EventBridge schedule (21:30 IST daily)",
    }


def handler(event, context):  # noqa: ANN001 - Lambda entry point
    """AWS Lambda entry point wired to the EventBridge rule in template.yaml."""
    result = run_sweep(int((event or {}).get("threshold_days", THRESHOLD_DAYS)))
    print(f"warmline sweep: {result['swept_households']} households, {len(result['created'])} escalations")
    return result


if __name__ == "__main__":
    import json

    print(json.dumps(run_sweep(), indent=2, default=str))
