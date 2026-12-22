"""Render the status page with made-up data, no AWS needed.

    python scripts/preview.py   ->  writes preview.html (open it in a browser)

The numbers are invented for the preview; the real page shows live data.
"""

import random
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cloudpulse.core import DOWN, UP, iso, summarize, utcnow  # noqa: E402
from cloudpulse.page import render  # noqa: E402

random.seed(7)
now = utcnow()


def fake_checks(base_ms, outage=None):
    items = []
    for i in range(288):
        at = now - timedelta(minutes=5 * (287 - i))
        ok = not (outage and outage[0] <= i < outage[1])
        items.append({"checked_at": iso(at), "ok": ok, "latency_ms": int(random.gauss(base_ms, base_ms * 0.2))})
    return items


targets = [
    {"name": "GitHub profile", "url": "https://github.com/naveen64221", "status": UP,
     "summary": summarize(fake_checks(180), now), "incidents": []},
    {"name": "DeployPilot repo", "url": "https://github.com/naveen64221/deploypilot", "status": UP,
     "summary": summarize(fake_checks(210, outage=(150, 156)), now),
     "incidents": [{"started_at": iso(now - timedelta(hours=11, minutes=30)), "downtime_seconds": 1800}]},
    {"name": "Demo site", "url": "https://github.com/naveen64221/cloudpulse-demo", "status": DOWN,
     "last_error": "HTTP 404", "summary": summarize(fake_checks(150, outage=(280, 288)), now),
     "incidents": [{"started_at": iso(now - timedelta(minutes=40)), "open": True, "error": "HTTP 404"}]},
]

out = Path("preview.html")
out.write_text(render("CloudPulse status (preview, sample data)", iso(now).replace("T", " ").rstrip("Z"), targets),
               encoding="utf-8")
print(f"wrote {out.resolve()}")
