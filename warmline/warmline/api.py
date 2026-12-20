"""Warmline HTTP API and UI.

The same app object is served by uvicorn locally and by Lambda (see
lambda_api.py) behind API Gateway.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .scoring import score_checkin
from .store import (
    CHECKINS,
    ESCALATIONS,
    HOUSEHOLDS,
    IST,
    ensure_tables,
    get_household,
    latest_checkin,
    list_checkins,
    list_households,
    open_escalations,
    put_checkin,
    put_escalation,
    reset_demo,
    resolve_escalations,
    table_stats,
    tables,
)
from .sweep import days_since, run_sweep

BASE = Path(__file__).resolve().parent.parent

app = FastAPI(title="Warmline", version="1.0.0")
app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")

ESCALATING = {"ESCALATE_NOW", "ESCALATE_VERIFY"}


class CheckInRequest(BaseModel):
    household_id: str
    volunteer: str = "Volunteer"
    note: str = ""
    answers: dict[str, Any] = Field(default_factory=dict)


@app.on_event("startup")
def _startup() -> None:
    ensure_tables()


@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(BASE / "templates" / "index.html"))


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "tables": list(tables().keys())}


@app.get("/api/state")
def state() -> dict[str, Any]:
    households = list_households()
    escalations = open_escalations()
    by_household = {e["household_id"]: e for e in escalations}
    enriched = []
    for h in households:
        last = latest_checkin(h["household_id"])
        quiet = days_since(last["created_at"]) if last else 99
        esc = by_household.get(h["household_id"])
        if esc:
            status = "ESCALATED"
        elif last and last["decision"] == "AUTO_CLEAR":
            status = "CLEARED"
        elif last:
            status = "OPEN"
        else:
            status = "NEVER CHECKED"
        enriched.append(
            {
                **h,
                "last_checkin": last,
                "quiet_days": quiet,
                "open_escalation": esc,
                "status": status,
            }
        )
    return {
        "households": enriched,
        "escalations": escalations,
        "stats": table_stats(),
        "now": datetime.now(IST).isoformat(timespec="seconds"),
    }


@app.post("/api/checkin")
def checkin(req: CheckInRequest) -> dict[str, Any]:
    household = get_household(req.household_id)
    if not household:
        raise HTTPException(status_code=404, detail="Unknown household")

    score = score_checkin(req.answers)
    created_at = datetime.now(IST).isoformat(timespec="seconds")
    record = {
        "household_id": req.household_id,
        "checkin_id": f"{datetime.now(IST).strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:6]}",
        "created_at": created_at,
        "volunteer": req.volunteer,
        "note": req.note,
        "answers": {k: v for k, v in req.answers.items() if v not in (None, "")},
        "risk": score.risk,
        "band": score.band,
        "confidence": score.confidence,
        "decision": score.decision,
        "decision_label": score.decision_label,
        "action": score.action,
        "reasons": score.reasons,
        "questions": score.questions,
    }
    saved = put_checkin(record)

    escalation = None
    resolved = 0
    if score.decision in ESCALATING:
        escalation = put_escalation(
            {
                "household_id": req.household_id,
                "escalation_id": f"ESC-{uuid.uuid4().hex[:10]}",
                "created_at": created_at,
                "kind": "CHECKIN",
                "priority": score.band,
                "reason": score.action,
                "questions": score.questions,
                "status": "OPEN",
                "source": "checkin-guardrail",
                "checkin_id": record["checkin_id"],
                "household_name": household["name"],
                "quiet_days": 0,
            }
        )
    elif score.decision == "AUTO_CLEAR":
        resolved = resolve_escalations(req.household_id)

    return {
        "score": score.to_dict(),
        "checkin": saved,
        "escalation": escalation,
        "resolved_escalations": resolved,
        "stats": table_stats(),
    }


@app.post("/api/sweep")
def sweep(threshold_days: int = 3) -> dict[str, Any]:
    result = run_sweep(threshold_days)
    result["stats"] = table_stats()
    return result


@app.post("/api/reset")
def reset() -> dict[str, Any]:
    reset_demo()
    return {"ok": True, "stats": table_stats()}


@app.get("/api/table/{name}")
def table_items(name: str) -> dict[str, Any]:
    mapping = {"households": HOUSEHOLDS, "checkins": CHECKINS, "escalations": ESCALATIONS}
    if name not in mapping:
        raise HTTPException(status_code=404, detail="Unknown table")
    resp = tables()[mapping[name]].scan(Limit=25)
    return {"table": mapping[name], "items": resp.get("Items", [])}


@app.get("/api/household/{household_id}/checkins")
def household_checkins(household_id: str) -> dict[str, Any]:
    return {"household_id": household_id, "checkins": list_checkins(household_id)}
