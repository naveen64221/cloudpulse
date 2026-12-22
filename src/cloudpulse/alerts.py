"""Alert messages sent through SNS (email)."""

from __future__ import annotations

from .core import DOWN, Event, format_duration


def subject(event: Event) -> str:
    # SNS subjects must be plain ASCII, one line, under 100 characters.
    word = "DOWN" if event.kind == DOWN else "RECOVERED"
    text = f"[CloudPulse] {word}: {event.name}"
    return text.encode("ascii", "replace").decode()[:99]


def body(event: Event, status_url: str | None = None) -> str:
    lines = []
    if event.kind == DOWN:
        lines += [
            f"{event.name} is DOWN.",
            "",
            f"URL:          {event.url}",
            f"Since:        {event.incident_start} (UTC)",
            f"Reason:       {event.error or 'unknown'}",
        ]
        if event.http_status:
            lines.append(f"HTTP status:  {event.http_status}")
        lines += ["", "You will get one more email when it recovers."]
    else:
        lines += [
            f"{event.name} is back UP.",
            "",
            f"URL:          {event.url}",
            f"Down from:    {event.incident_start} (UTC)",
            f"Back at:      {event.at} (UTC)",
            f"Downtime:     {format_duration(event.downtime_seconds)}",
        ]
    if status_url:
        lines += ["", f"Status page:  {status_url}"]
    lines += ["", "-- CloudPulse"]
    return "\n".join(lines)


def publish(sns, topic_arn: str, event: Event, status_url: str | None = None) -> None:
    sns.publish(TopicArn=topic_arn, Subject=subject(event), Message=body(event, status_url))
