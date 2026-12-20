"""DynamoDB access for Warmline.

Every write goes through the AWS SDK (boto3) to real DynamoDB tables. For the
demo and for local development the endpoint points at Amazon DynamoDB Local,
AWS's own local DynamoDB engine, so the API calls, table definitions, key
schemas and conditional writes are the same ones the Lambda functions make
against the real service. Point WARM_LINE_ENDPOINT at nothing and set real
credentials and the same code talks to DynamoDB in the cloud.
"""
from __future__ import annotations

import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key

REGION = os.environ.get("AWS_REGION", "us-east-1")
ENDPOINT = os.environ.get("WARM_LINE_ENDPOINT", "http://localhost:8000")
PREFIX = os.environ.get("WARM_LINE_TABLE_PREFIX", "warmline")
HOUSEHOLDS = f"{PREFIX}-households"
CHECKINS = f"{PREFIX}-checkins"
ESCALATIONS = f"{PREFIX}-escalations"
IST = timezone(timedelta(hours=5, minutes=30))


def _resource():
    kwargs: dict[str, Any] = {"region_name": REGION}
    if ENDPOINT:
        kwargs["endpoint_url"] = ENDPOINT
        # DynamoDB Local accepts any credentials; they are never real secrets.
        kwargs["aws_access_key_id"] = os.environ.get("AWS_ACCESS_KEY_ID", "local")
        kwargs["aws_secret_access_key"] = os.environ.get("AWS_SECRET_ACCESS_KEY", "local")
    return boto3.resource("dynamodb", **kwargs)


_resource_cache = None


def resource():
    global _resource_cache
    if _resource_cache is None:
        _resource_cache = _resource()
    return _resource_cache


def tables():
    r = resource()
    return {
        HOUSEHOLDS: r.Table(HOUSEHOLDS),
        CHECKINS: r.Table(CHECKINS),
        ESCALATIONS: r.Table(ESCALATIONS),
    }


def ensure_tables() -> list[str]:
    """Create the three tables if they are not there yet (idempotent)."""
    client = resource().meta.client
    existing = set(client.list_tables()["TableNames"])
    created = []
    specs = [
        (HOUSEHOLDS, [{"AttributeName": "household_id", "KeyType": "HASH"}]),
        (
            CHECKINS,
            [
                {"AttributeName": "household_id", "KeyType": "HASH"},
                {"AttributeName": "checkin_id", "KeyType": "RANGE"},
            ],
        ),
        (
            ESCALATIONS,
            [
                {"AttributeName": "household_id", "KeyType": "HASH"},
                {"AttributeName": "escalation_id", "KeyType": "RANGE"},
            ],
        ),
    ]
    for name, key_schema in specs:
        if name in existing:
            continue
        client.create_table(
            TableName=name,
            KeySchema=key_schema,
            AttributeDefinitions=[
                {"AttributeName": k["AttributeName"], "AttributeType": "S"} for k in key_schema
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        created.append(name)
    for name, _ in specs:
        client.get_waiter("table_exists").wait(TableName=name)
    return created


def now_iso() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


def _clean(value: Any) -> Any:
    """DynamoDB cannot store floats; convert to Decimal recursively."""
    if isinstance(value, float):
        return Decimal(str(round(value, 4)))
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        f = float(value)
        return int(f) if f.is_integer() else f
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    return value


# --------------------------------------------------------------------------
# households
# --------------------------------------------------------------------------
def put_household(h: dict[str, Any]) -> dict[str, Any]:
    item = _clean(dict(h))
    tables()[HOUSEHOLDS].put_item(Item=item)
    return _jsonable(item)


def get_household(household_id: str) -> dict[str, Any] | None:
    resp = tables()[HOUSEHOLDS].get_item(Key={"household_id": household_id})
    item = resp.get("Item")
    return _jsonable(item) if item else None


def list_households() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    kwargs: dict[str, Any] = {}
    while True:
        resp = tables()[HOUSEHOLDS].scan(**kwargs)
        items.extend(resp.get("Items", []))
        if "LastEvaluatedKey" not in resp:
            break
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    return sorted((_jsonable(i) for i in items), key=lambda h: h["name"])


# --------------------------------------------------------------------------
# check-ins
# --------------------------------------------------------------------------
def put_checkin(record: dict[str, Any]) -> dict[str, Any]:
    item = _clean(dict(record))
    started = time.perf_counter()
    tables()[CHECKINS].put_item(Item=item)
    write_ms = (time.perf_counter() - started) * 1000
    out = _jsonable(item)
    out["write_ms"] = round(write_ms, 1)
    return out


def latest_checkin(household_id: str) -> dict[str, Any] | None:
    resp = tables()[CHECKINS].query(
        KeyConditionExpression=Key("household_id").eq(household_id),
        ScanIndexForward=False,
        Limit=1,
    )
    items = resp.get("Items", [])
    return _jsonable(items[0]) if items else None


def list_checkins(household_id: str, limit: int = 10) -> list[dict[str, Any]]:
    resp = tables()[CHECKINS].query(
        KeyConditionExpression=Key("household_id").eq(household_id),
        ScanIndexForward=False,
        Limit=limit,
    )
    return [_jsonable(i) for i in resp.get("Items", [])]


# --------------------------------------------------------------------------
# escalations
# --------------------------------------------------------------------------
def put_escalation(record: dict[str, Any]) -> dict[str, Any]:
    item = _clean(dict(record))
    tables()[ESCALATIONS].put_item(Item=item)
    return _jsonable(item)


def open_escalations() -> list[dict[str, Any]]:
    resp = tables()[ESCALATIONS].scan()
    items = [_jsonable(i) for i in resp.get("Items", []) if i.get("status") == "OPEN"]
    return sorted(items, key=lambda e: e["created_at"], reverse=True)


def resolve_escalations(household_id: str) -> int:
    table = tables()[ESCALATIONS]
    resp = table.query(KeyConditionExpression=Key("household_id").eq(household_id))
    n = 0
    for item in resp.get("Items", []):
        if item.get("status") == "OPEN":
            table.update_item(
                Key={"household_id": household_id, "escalation_id": item["escalation_id"]},
                UpdateExpression="SET #s = :s",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":s": "RESOLVED"},
            )
            n += 1
    return n


# --------------------------------------------------------------------------
# introspection for the AWS panel in the UI
# --------------------------------------------------------------------------
def table_stats() -> dict[str, Any]:
    out: dict[str, Any] = {"endpoint": ENDPOINT or "aws", "region": REGION, "tables": {}}
    for name, table in tables().items():
        started = time.perf_counter()
        resp = table.scan()
        ms = (time.perf_counter() - started) * 1000
        items = [_jsonable(i) for i in resp.get("Items", [])]
        latest = max(items, key=lambda i: i.get("created_at") or i.get("checkin_id") or "") if items else None
        out["tables"][name] = {
            "count": len(items),
            "scan_ms": round(ms, 1),
            "sample": latest,
        }
    return out


def seed_demo() -> None:
    """A small street in Patna, so the app has something to reason about."""
    households = [
        {
            "household_id": "HH-001",
            "name": "Savitri Devi",
            "age": 78,
            "area": "Rajendra Nagar, Patna",
            "lives_alone": True,
            "conditions": "BP, arthritis, lives on the first floor",
            "phone": "+91 98xxxxxx21",
            "volunteer": "Ravi Kumar",
        },
        {
            "household_id": "HH-002",
            "name": "Ram Prasad Singh",
            "age": 81,
            "area": "Rajendra Nagar, Patna",
            "lives_alone": True,
            "conditions": "Diabetes, walks with a stick",
            "phone": "+91 98xxxxxx34",
            "volunteer": "Ravi Kumar",
        },
        {
            "household_id": "HH-003",
            "name": "Fatima Begum",
            "age": 74,
            "area": "Kankarbagh, Patna",
            "lives_alone": False,
            "conditions": "Asthma, lives with her son",
            "phone": "+91 98xxxxxx57",
            "volunteer": "Nusrat Jahan",
        },
        {
            "household_id": "HH-004",
            "name": "Mohan Lal Yadav",
            "age": 69,
            "area": "Kankarbagh, Patna",
            "lives_alone": True,
            "conditions": "Recovering from a chest infection",
            "phone": "+91 98xxxxxx66",
            "volunteer": "Nusrat Jahan",
        },
        {
            "household_id": "HH-005",
            "name": "Anjali Mishra",
            "age": 72,
            "area": "Boring Road, Patna",
            "lives_alone": True,
            "conditions": "No diagnosed conditions, hard of hearing",
            "phone": "+91 98xxxxxx78",
            "volunteer": "Deepak Ranjan",
        },
        {
            "household_id": "HH-006",
            "name": "Abdul Rahman",
            "age": 85,
            "area": "Boring Road, Patna",
            "lives_alone": False,
            "conditions": "Bedbound after a hip fracture, on daily medication",
            "phone": "+91 98xxxxxx90",
            "volunteer": "Deepak Ranjan",
        },
    ]
    for h in households:
        put_household({**h, "created_at": now_iso()})

    # A week of visits, so the sweep has a real "quiet" household to find.
    history = [
        ("HH-001", "Ravi Kumar", 1, {
            "heating": "blanket_only", "room_temp_c": 14, "temp_source": "reported",
            "answered_by": "resident", "food_today": "yes", "meds_taken": "yes",
            "mobility": "needs_help", "last_seen_days": 0, "power_hours_off": 2, "alone": "yes"}),
        ("HH-002", "Ravi Kumar", 0, {
            "heating": "electric", "room_temp_c": 21, "temp_source": "measured",
            "answered_by": "resident", "food_today": "yes", "meds_taken": "yes",
            "mobility": "independent", "last_seen_days": 0, "power_hours_off": 0, "alone": "yes"}),
        ("HH-003", "Nusrat Jahan", 1, {
            "heating": "gas", "room_temp_c": 17, "temp_source": "measured",
            "answered_by": "resident", "food_today": "yes", "meds_taken": "yes",
            "mobility": "independent", "last_seen_days": 0, "power_hours_off": 1, "alone": "no"}),
        ("HH-004", "Nusrat Jahan", 4, {
            "heating": "blanket_only", "room_temp_c": 13, "temp_source": "reported",
            "answered_by": "resident", "food_today": "yes", "meds_taken": "yes",
            "mobility": "needs_help", "last_seen_days": 0, "power_hours_off": 3, "alone": "yes"}),
        ("HH-005", "Deepak Ranjan", 2, {
            "heating": "electric", "room_temp_c": 19, "temp_source": "measured",
            "answered_by": "resident", "food_today": "yes", "meds_taken": "not_prescribed",
            "mobility": "independent", "last_seen_days": 0, "power_hours_off": 0, "alone": "yes"}),
        ("HH-006", "Deepak Ranjan", 0, {
            "heating": "electric", "room_temp_c": 19, "temp_source": "measured",
            "answered_by": "resident", "food_today": "yes", "meds_taken": "yes",
            "mobility": "bedbound", "last_seen_days": 0, "power_hours_off": 1, "alone": "no"}),
    ]
    from .scoring import score_checkin

    for household_id, volunteer, days_ago, answers in history:
        s = score_checkin(answers)
        ts = datetime.now(IST) - timedelta(days=days_ago)
        put_checkin({
            "household_id": household_id,
            "checkin_id": f"{ts.strftime('%Y%m%dT%H%M%S')}-seed",
            "created_at": ts.isoformat(timespec="seconds"),
            "volunteer": volunteer,
            "note": "seeded visit",
            "answers": answers,
            "risk": s.risk,
            "band": s.band,
            "confidence": s.confidence,
            "decision": s.decision,
            "decision_label": s.decision_label,
            "action": s.action,
            "reasons": s.reasons,
            "questions": s.questions,
        })


def reset_demo() -> None:
    for name, table in tables().items():
        resp = table.scan()
        key_names = [k["AttributeName"] for k in table.key_schema]
        with table.batch_writer() as batch:
            for item in resp.get("Items", []):
                batch.delete_item(Key={k: item[k] for k in key_names})
    seed_demo()
