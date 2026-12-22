"""HTTP probe: fetch a URL and report UP/DOWN with latency. Standard library only,
so the Lambda zip needs no dependencies."""

from __future__ import annotations

import socket
import ssl
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from .core import CheckResult, iso, utcnow

USER_AGENT = "CloudPulse/1.0 (+https://github.com/naveen64221/cloudpulse)"
MAX_BODY = 512 * 1024  # only read this much when looking for an expected keyword


def check(target: dict, timeout: float = 10.0) -> CheckResult:
    """One check. A site is UP when it answers 2xx/3xx in time and, if the target
    has an `expect` keyword, the page contains it."""
    name, url = target["name"], target["url"]
    expect = target.get("expect")
    checked_at = iso(utcnow())
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:  # noqa: S310 (URLs come from our own config)
            status = resp.status
            body = resp.read(MAX_BODY) if expect else b""
        latency = int((time.perf_counter() - started) * 1000)
        if expect and expect.encode() not in body:
            return CheckResult(name, url, False, checked_at, latency, status, f"expected text {expect!r} not found")
        return CheckResult(name, url, 200 <= status < 400, checked_at, latency, status)
    except urllib.error.HTTPError as exc:  # server answered, but with 4xx/5xx
        latency = int((time.perf_counter() - started) * 1000)
        return CheckResult(name, url, False, checked_at, latency, exc.code, f"HTTP {exc.code}")
    except TimeoutError:
        return CheckResult(name, url, False, checked_at, None, None, f"timed out after {timeout:g}s")
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, (TimeoutError, socket.timeout)):
            return CheckResult(name, url, False, checked_at, None, None, f"timed out after {timeout:g}s")
        if isinstance(reason, ssl.SSLError):
            return CheckResult(name, url, False, checked_at, None, None, f"TLS error: {reason.reason or reason}")
        if isinstance(reason, socket.gaierror):
            return CheckResult(name, url, False, checked_at, None, None, "DNS lookup failed")
        return CheckResult(name, url, False, checked_at, None, None, f"connection failed: {reason}")
    except Exception as exc:  # never let one bad target break the whole run
        return CheckResult(name, url, False, checked_at, None, None, f"{type(exc).__name__}: {exc}")


def check_all(targets: list[dict], timeout: float = 10.0, workers: int = 8) -> list[CheckResult]:
    """Check every target in parallel; results keep the order of `targets`."""
    if not targets:
        return []
    with ThreadPoolExecutor(max_workers=min(workers, len(targets))) as pool:
        return list(pool.map(lambda t: check(t, timeout), targets))
