"""Integration tests: the API against Amazon DynamoDB Local.

Run with DynamoDB Local listening on localhost:8000 (scripts/run_local.sh
starts it), or set WARM_LINE_ENDPOINT to another endpoint.
"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ.setdefault("WARM_LINE_ENDPOINT", "http://localhost:8000")

fastapi_testclient = pytest.importorskip("fastapi.testclient")

from fastapi.testclient import TestClient  # noqa: E402

from warmline import api  # noqa: E402
from warmline.store import ensure_tables, reset_demo  # noqa: E402


@pytest.fixture(scope="module")
def client():
    ensure_tables()
    reset_demo()
    with TestClient(api.app) as c:
        yield c


def test_state_lists_seeded_households(client):
    r = client.get("/api/state")
    assert r.status_code == 200
    body = r.json()
    assert len(body["households"]) == 6
    assert "warmline-checkins" in body["stats"]["tables"]


def test_checkin_is_written_and_scored(client):
    r = client.post(
        "/api/checkin",
        json={
            "household_id": "HH-001",
            "volunteer": "Ravi Kumar",
            "answers": {
                "heating": "none", "room_temp_c": 6, "temp_source": "measured",
                "answered_by": "resident", "food_today": "no", "meds_taken": "no",
                "mobility": "bedbound", "last_seen_days": 0, "power_hours_off": 9,
                "alone": "yes",
            },
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["score"]["band"] == "URGENT"
    assert body["escalation"]["status"] == "OPEN"
    assert body["checkin"]["checkin_id"]

    state = client.get("/api/state").json()
    hh = next(h for h in state["households"] if h["household_id"] == "HH-001")
    assert hh["status"] == "ESCALATED"
    assert hh["last_checkin"]["band"] == "URGENT"


def test_clear_checkin_resolves_the_escalation(client):
    r = client.post(
        "/api/checkin",
        json={
            "household_id": "HH-001",
            "volunteer": "Ravi Kumar",
            "answers": {
                "heating": "electric", "room_temp_c": 21, "temp_source": "measured",
                "answered_by": "resident", "food_today": "yes", "meds_taken": "yes",
                "mobility": "independent", "last_seen_days": 0, "power_hours_off": 0,
                "alone": "yes",
            },
        },
    )
    body = r.json()
    assert body["score"]["decision"] == "AUTO_CLEAR"
    assert body["resolved_escalations"] >= 1


def test_sweep_opens_escalations_for_quiet_households(client):
    reset_demo()
    r = client.post("/api/sweep")
    assert r.status_code == 200
    body = r.json()
    assert body["swept_households"] == 6
    names = [c["household_name"] for c in body["created"]]
    assert "Mohan Lal Yadav" in names
