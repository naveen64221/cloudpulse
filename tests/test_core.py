from datetime import UTC, datetime, timedelta

import pytest

from cloudpulse.core import (
    DOWN,
    RECOVERED,
    UNKNOWN,
    UP,
    CheckResult,
    TargetState,
    evaluate,
    format_duration,
    iso,
    percentile,
    summarize,
)

T0 = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def res(ok, minutes=0, error=None):
    return CheckResult("site", "https://x.test", ok, iso(T0 + timedelta(minutes=minutes)),
                       latency_ms=100 if ok else None, error=error)


def run(seq, threshold=2):
    """Feed a list of (ok, minute) checks; return final state and all events."""
    state, events = TargetState(), []
    for ok, minute in seq:
        state, event = evaluate(state, res(ok, minute), threshold)
        if event:
            events.append(event)
    return state, events


def test_first_success_marks_up_without_alert():
    state, events = run([(True, 0)])
    assert state.status == UP and state.since == iso(T0) and events == []


def test_single_failure_is_not_an_outage():
    state, events = run([(True, 0), (False, 5), (True, 10)])
    assert state.status == UP and events == []
    assert state.since == iso(T0)  # the UP streak never ended


def test_two_failures_in_a_row_alert_once():
    state, events = run([(True, 0), (False, 5), (False, 10), (False, 15), (False, 20)])
    assert [e.kind for e in events] == [DOWN]
    assert state.status == DOWN and state.consecutive_failures == 4
    assert events[0].incident_start == iso(T0 + timedelta(minutes=5))  # first failed check, not the alert time


def test_recovery_reports_downtime_from_first_failure():
    _, events = run([(True, 0), (False, 5), (False, 10), (True, 25)])
    assert [e.kind for e in events] == [DOWN, RECOVERED]
    assert events[1].downtime_seconds == 20 * 60


def test_flapping_does_not_spam():
    seq = [(i % 2 == 0, i * 5) for i in range(10)]  # up, down, up, down...
    _, events = run(seq)
    assert events == []


def test_threshold_one_alerts_immediately():
    _, events = run([(False, 0)], threshold=1)
    assert [e.kind for e in events] == [DOWN]


def test_site_down_from_the_start_alerts():
    state, events = run([(False, 0), (False, 5)])
    assert state.status == DOWN and [e.kind for e in events] == [DOWN]


def test_unknown_stays_unknown_after_one_failure():
    state, _ = run([(False, 0)])
    assert state.status == UNKNOWN and state.consecutive_failures == 1


def test_bad_threshold_rejected():
    with pytest.raises(ValueError):
        evaluate(TargetState(), res(True), 0)


def test_percentile_nearest_rank():
    assert percentile([], 50) is None
    assert percentile([5], 95) == 5
    values = list(range(1, 101))
    assert percentile(values, 50) == 50
    assert percentile(values, 95) == 95


def test_summarize_uptime_latency_and_bars():
    now = T0 + timedelta(hours=24)
    items = []
    for i in range(288):  # one check every 5 minutes for 24h
        at = T0 + timedelta(minutes=5 * i + 1)
        ok = not (100 <= i < 106)  # 30 minutes down
        items.append({"checked_at": iso(at), "ok": ok, "latency_ms": 200 if ok else None})
    items.append({"checked_at": iso(T0 - timedelta(hours=1)), "ok": False})  # older than 24h: ignored
    s = summarize(items, now)
    assert s.checks == 288 and s.up_checks == 282
    assert s.uptime_pct == pytest.approx(97.92)
    assert s.p50_ms == 200 and s.p95_ms == 200
    assert len(s.bars) == 48
    assert "down" in s.bars or "partial" in s.bars
    assert s.bars.count("up") >= 45


def test_summarize_empty():
    s = summarize([], T0)
    assert s.uptime_pct is None and s.bars == ["none"] * 48


@pytest.mark.parametrize("seconds,text", [(None, "-"), (5, "5s"), (65, "1m 5s"), (3700, "1h 1m")])
def test_format_duration(seconds, text):
    assert format_duration(seconds) == text
