"""Probe tests against a real local HTTP server (no internet needed)."""

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from cloudpulse.probe import check, check_all


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path == "/ok":
            self._send(200, b"hello CloudPulse")
        elif self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/ok")
            self.end_headers()
        elif self.path == "/500":
            self._send(500, b"boom")
        elif self.path == "/slow":
            time.sleep(2)
            self._send(200, b"late")
        else:
            self._send(404, b"nope")

    def _send(self, code, body):
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def base():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def t(base, path, **kw):
    return {"name": path, "url": base + path, **kw}


def test_ok(base):
    r = check(t(base, "/ok"))
    assert r.ok and r.http_status == 200 and r.latency_ms is not None and r.error is None


def test_redirect_followed(base):
    assert check(t(base, "/redirect")).ok


def test_server_error_is_down(base):
    r = check(t(base, "/500"))
    assert not r.ok and r.http_status == 500 and r.error == "HTTP 500"


def test_not_found_is_down(base):
    r = check(t(base, "/missing"))
    assert not r.ok and r.http_status == 404


def test_expected_keyword(base):
    assert check(t(base, "/ok", expect="CloudPulse")).ok
    r = check(t(base, "/ok", expect="Maintenance"))
    assert not r.ok and "not found" in r.error


def test_timeout(base):
    r = check(t(base, "/slow"), timeout=0.5)
    assert not r.ok and "timed out" in r.error


def test_connection_refused():
    r = check({"name": "closed", "url": "http://127.0.0.1:9/"}, timeout=2)
    # Linux refuses at once; Windows retries the connection and may time out instead.
    assert not r.ok and (r.error.startswith("connection failed") or "timed out" in r.error)


def test_dns_failure():
    r = check({"name": "nxdomain", "url": "http://does-not-exist.invalid/"}, timeout=3)
    assert not r.ok
    assert r.error == "DNS lookup failed" or r.error.startswith(("connection failed", "timed out"))


def test_check_all_keeps_order_and_runs_in_parallel(base):
    targets = [t(base, "/slow"), t(base, "/ok"), t(base, "/slow")]
    started = time.perf_counter()
    results = check_all(targets, timeout=5)
    assert [r.name for r in results] == ["/slow", "/ok", "/slow"]
    assert time.perf_counter() - started < 3.5  # 2 slow checks ran at the same time


def test_check_all_empty():
    assert check_all([]) == []
