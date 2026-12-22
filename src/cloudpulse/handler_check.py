"""Lambda #1, run by EventBridge every 5 minutes: check every target, store the
result, and email an alert when a site goes down or comes back."""

from __future__ import annotations

import json
import logging

import boto3

from . import alerts, config, store
from .core import evaluate
from .probe import check_all

log = logging.getLogger()
log.setLevel(logging.INFO)


def run(settings: config.Settings, table, sns) -> dict:
    results = check_all(settings.targets, timeout=settings.timeout_seconds)
    events = []
    for result in results:
        prev = store.get_state(table, result.name)
        state, event = evaluate(prev, result, settings.failure_threshold)
        store.save_check(table, result, state)
        # One JSON line per check: easy to search in CloudWatch Logs Insights.
        log.info(json.dumps({"check": result.name, "ok": result.ok, "latency_ms": result.latency_ms,
                             "http_status": result.http_status, "error": result.error, "status": state.status}))
        if event:
            store.record_incident(table, event)
            if settings.topic_arn:
                alerts.publish(sns, settings.topic_arn, event, settings.status_url)
            events.append({"kind": event.kind, "name": event.name})
            log.warning(json.dumps({"alert": event.kind, "target": event.name}))
    return {
        "checked": len(results),
        "up": sum(r.ok for r in results),
        "down": [r.name for r in results if not r.ok],
        "alerts": events,
    }


def handler(event, context):  # noqa: ARG001 (Lambda signature)
    settings = config.load()
    table = boto3.resource("dynamodb").Table(settings.table_name)
    sns = boto3.client("sns")
    return run(settings, table, sns)
