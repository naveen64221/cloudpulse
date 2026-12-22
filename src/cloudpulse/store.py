"""DynamoDB access. One table, one partition per target:

    pk = "T#<name>"   sk = "STATE"                  -> current state (one item)
    pk = "T#<name>"   sk = "CHECK#<iso time>"        -> one item per check (kept 30 days)
    pk = "T#<name>"   sk = "INCIDENT#<iso start>"    -> one item per outage (kept 90 days)

ISO timestamps sort as text, so "last 24h" is a single range query.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from boto3.dynamodb.conditions import Key

from .core import CheckResult, Event, TargetState, iso, parse_iso

CHECK_TTL_DAYS = 30
INCIDENT_TTL_DAYS = 90


def _pk(name: str) -> str:
    return f"T#{name}"


def _ttl(at: str, days: int) -> int:
    return int((parse_iso(at) + timedelta(days=days)).timestamp())


def _clean(item: dict) -> dict:
    """DynamoDB returns Decimal for numbers; turn them back into ints."""
    out = {}
    for key, value in item.items():
        if isinstance(value, Decimal):
            value = int(value) if value == value.to_integral_value() else float(value)
        out[key] = value
    return out


def get_state(table, name: str) -> TargetState:
    item = table.get_item(Key={"pk": _pk(name), "sk": "STATE"}).get("Item")
    if not item:
        return TargetState()
    item = _clean(item)
    return TargetState(
        status=item.get("status", "UNKNOWN"),
        consecutive_failures=item.get("consecutive_failures", 0),
        since=item.get("since"),
        incident_start=item.get("incident_start"),
    )


def save_check(table, result: CheckResult, state: TargetState) -> None:
    check = {
        "pk": _pk(result.name),
        "sk": f"CHECK#{result.checked_at}",
        "checked_at": result.checked_at,
        "ok": result.ok,
        "expires_at": _ttl(result.checked_at, CHECK_TTL_DAYS),
    }
    for key in ("latency_ms", "http_status", "error"):
        value = getattr(result, key)
        if value is not None:
            check[key] = value
    table.put_item(Item=check)

    state_item = {
        "pk": _pk(result.name),
        "sk": "STATE",
        "name": result.name,
        "url": result.url,
        "status": state.status,
        "consecutive_failures": state.consecutive_failures,
        "last_checked_at": result.checked_at,
        "last_ok": result.ok,
    }
    for key in ("since", "incident_start"):
        value = getattr(state, key)
        if value:
            state_item[key] = value
    if result.latency_ms is not None:
        state_item["last_latency_ms"] = result.latency_ms
    if result.error:
        state_item["last_error"] = result.error
    table.put_item(Item=state_item)


def record_incident(table, event: Event) -> None:
    """Open an incident when a site goes DOWN; close it when it RECOVERS."""
    key = {"pk": _pk(event.name), "sk": f"INCIDENT#{event.incident_start}"}
    if event.kind == "DOWN":
        item = {**key, "started_at": event.incident_start, "url": event.url, "open": True,
                "expires_at": _ttl(event.incident_start, INCIDENT_TTL_DAYS)}
        if event.error:
            item["error"] = event.error
        table.put_item(Item=item)
    else:
        table.update_item(
            Key=key,
            UpdateExpression="SET #o = :f, ended_at = :e, downtime_seconds = :d",
            ExpressionAttributeNames={"#o": "open"},
            ExpressionAttributeValues={":f": False, ":e": event.at, ":d": event.downtime_seconds or 0},
        )


def recent_checks(table, name: str, since: datetime) -> list[dict]:
    items: list[dict] = []
    kwargs = {
        "KeyConditionExpression": Key("pk").eq(_pk(name)) & Key("sk").between(f"CHECK#{iso(since)}", "CHECK#~"),
        "ProjectionExpression": "checked_at, ok, latency_ms",
    }
    while True:
        page = table.query(**kwargs)
        items.extend(_clean(i) for i in page.get("Items", []))
        if "LastEvaluatedKey" not in page:
            return items
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def recent_incidents(table, name: str, limit: int = 5) -> list[dict]:
    page = table.query(
        KeyConditionExpression=Key("pk").eq(_pk(name)) & Key("sk").begins_with("INCIDENT#"),
        ScanIndexForward=False,
        Limit=limit,
    )
    return [_clean(i) for i in page.get("Items", [])]


def all_states(table, names: list[str]) -> dict[str, dict]:
    out = {}
    for name in names:
        item = table.get_item(Key={"pk": _pk(name), "sk": "STATE"}).get("Item")
        if item:
            out[name] = _clean(item)
    return out
