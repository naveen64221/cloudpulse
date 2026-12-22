"""Pure logic: no AWS, no network. Everything here is easy to unit-test.

- evaluate(): turns one check result into the next state, plus an alert event
  when a site really goes down (N failures in a row) or comes back up.
- summarize(): turns 24h of check results into uptime %, latency percentiles
  and the little 48-bar history shown on the status page.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

UP = "UP"
DOWN = "DOWN"
UNKNOWN = "UNKNOWN"
RECOVERED = "RECOVERED"


def utcnow() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def iso(ts: datetime) -> str:
    return ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


@dataclass
class CheckResult:
    name: str
    url: str
    ok: bool
    checked_at: str
    latency_ms: int | None = None
    http_status: int | None = None
    error: str | None = None


@dataclass
class TargetState:
    """What we remember about a target between runs."""

    status: str = UNKNOWN
    consecutive_failures: int = 0
    since: str | None = None  # when the current status started
    incident_start: str | None = None  # first failed check of the open incident


@dataclass
class Event:
    kind: str  # "DOWN" or "RECOVERED"
    name: str
    url: str
    at: str
    incident_start: str
    downtime_seconds: int | None = None
    error: str | None = None
    http_status: int | None = None
    extra: dict = field(default_factory=dict)


def evaluate(prev: TargetState, result: CheckResult, failure_threshold: int = 2) -> tuple[TargetState, Event | None]:
    """Next state for a target, and an alert event if one should be sent.

    A single failed check is not an outage: networks blip. We only alert after
    `failure_threshold` failures in a row, and we alert exactly once per incident.
    """
    if failure_threshold < 1:
        raise ValueError("failure_threshold must be >= 1")

    if result.ok:
        if prev.status == DOWN:
            start = prev.incident_start or result.checked_at
            downtime = int((parse_iso(result.checked_at) - parse_iso(start)).total_seconds())
            event = Event(RECOVERED, result.name, result.url, result.checked_at, start, downtime_seconds=downtime)
            return TargetState(UP, 0, result.checked_at, None), event
        since = prev.since if prev.status == UP else result.checked_at
        return TargetState(UP, 0, since, None), None

    failures = prev.consecutive_failures + 1
    incident_start = prev.incident_start or result.checked_at
    if prev.status == DOWN:
        return TargetState(DOWN, failures, prev.since, incident_start), None
    if failures >= failure_threshold:
        event = Event(
            DOWN, result.name, result.url, result.checked_at, incident_start,
            error=result.error, http_status=result.http_status,
        )
        return TargetState(DOWN, failures, incident_start, incident_start), event
    # Failed, but not enough times in a row yet: keep the old status.
    return TargetState(prev.status, failures, prev.since, incident_start), None



def percentile(values: list[int], pct: float) -> int | None:
    """Nearest-rank percentile. Returns None for an empty list."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, -(-len(ordered) * pct // 100))  # ceil without math import
    return ordered[int(rank) - 1]


@dataclass
class Summary:
    checks: int
    up_checks: int
    uptime_pct: float | None
    p50_ms: int | None
    p95_ms: int | None
    bars: list[str]  # oldest -> newest: "up", "down", "partial" or "none"


def summarize(results: list[dict], now: datetime, hours: int = 24, buckets: int = 48) -> Summary:
    """Uptime and latency over the last `hours`, plus a bar per time bucket.

    `results` are stored check items: {"checked_at": iso, "ok": bool, "latency_ms": int|None}.
    """
    start = now - timedelta(hours=hours)
    width = timedelta(hours=hours) / buckets
    counts = [[0, 0] for _ in range(buckets)]  # [up, total] per bucket
    latencies: list[int] = []
    up = total = 0
    for item in results:
        at = parse_iso(item["checked_at"])
        if not (start <= at <= now):
            continue
        total += 1
        idx = min(buckets - 1, int((at - start) / width))
        counts[idx][1] += 1
        if item.get("ok"):
            up += 1
            counts[idx][0] += 1
            if item.get("latency_ms") is not None:
                latencies.append(int(item["latency_ms"]))

    bars = []
    for ups, n in counts:
        if n == 0:
            bars.append("none")
        elif ups == n:
            bars.append("up")
        elif ups == 0:
            bars.append("down")
        else:
            bars.append("partial")

    uptime = round(100.0 * up / total, 2) if total else None
    return Summary(total, up, uptime, percentile(latencies, 50), percentile(latencies, 95), bars)


def format_duration(seconds: int | None) -> str:
    if seconds is None:
        return "-"
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"
