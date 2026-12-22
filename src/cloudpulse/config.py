"""Settings come from Lambda environment variables (set by Terraform)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    table_name: str
    topic_arn: str | None
    targets: list[dict]
    failure_threshold: int = 2
    timeout_seconds: float = 10.0
    title: str = "CloudPulse status"
    status_url: str | None = None


def load(env: dict | None = None) -> Settings:
    env = os.environ if env is None else env
    targets = json.loads(env.get("TARGETS", "[]"))
    names = [t.get("name") for t in targets]
    if any(not t.get("name") or not t.get("url") for t in targets):
        raise ValueError("every target needs a name and a url")
    if len(set(names)) != len(names):
        raise ValueError("target names must be unique")
    return Settings(
        table_name=env["TABLE_NAME"],
        topic_arn=env.get("TOPIC_ARN") or None,
        targets=targets,
        failure_threshold=int(env.get("FAILURE_THRESHOLD", "2")),
        timeout_seconds=float(env.get("TIMEOUT_SECONDS", "10")),
        title=env.get("PAGE_TITLE", "CloudPulse status"),
        status_url=env.get("STATUS_URL") or None,
    )
