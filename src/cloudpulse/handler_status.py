"""Lambda #2, behind a public Function URL: the status page and a JSON API.

    GET /             -> HTML status page
    GET /api/status   -> the same data as JSON
    GET /healthz      -> "ok" (for smoke tests)
"""

from __future__ import annotations

import json
from datetime import timedelta

import boto3

from . import config, page, store
from .core import UNKNOWN, iso, summarize, utcnow


def collect(settings: config.Settings, table) -> tuple[str, list[dict]]:
    now = utcnow()
    since = now - timedelta(hours=24)
    states = store.all_states(table, [t["name"] for t in settings.targets])
    rows = []
    for target in settings.targets:
        state = states.get(target["name"], {})
        summary = summarize(store.recent_checks(table, target["name"], since), now)
        rows.append({
            "name": target["name"],
            "url": target["url"],
            "status": state.get("status", UNKNOWN),
            "since": state.get("since"),
            "last_checked_at": state.get("last_checked_at"),
            "last_latency_ms": state.get("last_latency_ms"),
            "last_error": state.get("last_error"),
            "summary": summary,
            "incidents": store.recent_incidents(table, target["name"]),
        })
    return iso(now), rows


def _response(status: int, body: str, content_type: str) -> dict:
    return {
        "statusCode": status,
        "headers": {
            "content-type": content_type,
            "cache-control": "public, max-age=60",
            "x-content-type-options": "nosniff",
        },
        "body": body,
    }


def route(event: dict, settings: config.Settings, table) -> dict:
    path = event.get("rawPath") or "/"
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    if method not in ("GET", "HEAD"):
        return _response(405, "method not allowed", "text/plain")
    if path == "/healthz":
        return _response(200, "ok", "text/plain")
    if path not in ("/", "/api/status"):
        return _response(404, "not found", "text/plain")

    generated_at, rows = collect(settings, table)
    if path == "/api/status":
        data = {
            "generated_at": generated_at,
            "targets": [
                {**{k: v for k, v in r.items() if k != "summary"},
                 "uptime_24h_pct": r["summary"].uptime_pct, "checks_24h": r["summary"].checks,
                 "latency_p50_ms": r["summary"].p50_ms, "latency_p95_ms": r["summary"].p95_ms}
                for r in rows
            ],
        }
        return _response(200, json.dumps(data, indent=2, default=str), "application/json")
    html = page.render(settings.title, generated_at.replace("T", " ").rstrip("Z"), rows)
    return _response(200, html, "text/html; charset=utf-8")


def handler(event, context):  # noqa: ARG001
    settings = config.load()
    table = boto3.resource("dynamodb").Table(settings.table_name)
    return route(event, settings, table)
