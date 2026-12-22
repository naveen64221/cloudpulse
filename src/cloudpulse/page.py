"""Renders the public status page: one self-contained HTML file, no external assets."""

from __future__ import annotations

from html import escape

from .core import DOWN, UP, Summary, format_duration


def _pill(status: str) -> str:
    label = {UP: "Operational", DOWN: "Down"}.get(status, "Waiting for first check")
    css = {UP: "up", DOWN: "down"}.get(status, "unknown")
    return f'<span class="pill {css}">{label}</span>'


def _bars(bars: list[str]) -> str:
    titles = {"up": "all checks up", "down": "all checks failed", "partial": "some checks failed", "none": "no data"}
    cells = "".join(f'<i class="b {b}" title="{titles[b]}"></i>' for b in bars)
    return f'<div class="bars" aria-label="last 24 hours">{cells}</div>'


def _fmt_ms(value: int | None) -> str:
    return "-" if value is None else f"{value} ms"


def render(title: str, generated_at: str, targets: list[dict]) -> str:
    """`targets`: [{name, url, status, summary: Summary, incidents: [..], last_error}]"""
    down = [t for t in targets if t["status"] == DOWN]
    if not targets:
        banner = ('<div class="banner unknown">No targets configured</div>')
    elif down:
        names = ", ".join(escape(t["name"]) for t in down)
        banner = f'<div class="banner down">{len(down)} of {len(targets)} down: {names}</div>'
    elif all(t["status"] == UP for t in targets):
        banner = '<div class="banner up">All systems operational</div>'
    else:
        banner = '<div class="banner unknown">Collecting data…</div>'

    cards = []
    for t in targets:
        s: Summary = t["summary"]
        uptime = "-" if s.uptime_pct is None else f"{s.uptime_pct:.2f}%"
        incidents = ""
        if t["incidents"]:
            rows = []
            for inc in t["incidents"]:
                if inc.get("open"):
                    rows.append(f'<li><b class="red">Ongoing</b> since {escape(inc["started_at"])}'
                                f'{" · " + escape(inc["error"]) if inc.get("error") else ""}</li>')
                else:
                    rows.append(f'<li>{escape(inc["started_at"])} · down '
                                f'{format_duration(inc.get("downtime_seconds"))}</li>')
            incidents = f'<details><summary>Recent incidents</summary><ul>{"".join(rows)}</ul></details>'
        error = ""
        if t["status"] == DOWN and t.get("last_error"):
            error = f'<p class="err">Last error: {escape(t["last_error"])}</p>'
        cards.append(f"""
<section class="card">
  <div class="row"><h2>{escape(t["name"])}</h2>{_pill(t["status"])}</div>
  <a class="url" href="{escape(t["url"], quote=True)}" rel="nofollow noopener">{escape(t["url"])}</a>
  {error}
  {_bars(s.bars)}
  <div class="legend"><span>24h ago</span><span>now</span></div>
  <dl>
    <div><dt>Uptime 24h</dt><dd>{uptime}</dd></div>
    <div><dt>Latency p50</dt><dd>{_fmt_ms(s.p50_ms)}</dd></div>
    <div><dt>Latency p95</dt><dd>{_fmt_ms(s.p95_ms)}</dd></div>
    <div><dt>Checks 24h</dt><dd>{s.checks}</dd></div>
  </dl>
  {incidents}
</section>""")

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="60">
<title>{escape(title)}</title>
<style>
:root{{--bg:#0f1419;--card:#182029;--line:#26313d;--text:#e6edf3;--muted:#8b98a5;
--up:#2ea043;--down:#e5534b;--part:#d29922;--none:#2d3741}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}}
main{{max-width:760px;margin:0 auto;padding:32px 16px 48px}}
h1{{font-size:24px;margin:0 0 4px}} .sub{{color:var(--muted);margin:0 0 20px;font-size:13px}}
.banner{{padding:14px 18px;border-radius:10px;font-weight:600;margin-bottom:20px}}
.banner.up{{background:rgba(46,160,67,.15);border:1px solid var(--up)}}
.banner.down{{background:rgba(229,83,75,.15);border:1px solid var(--down)}}
.banner.unknown{{background:var(--card);border:1px solid var(--line)}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin-bottom:14px}}
.row{{display:flex;justify-content:space-between;align-items:center;gap:12px}}
h2{{font-size:17px;margin:0}}
.url{{color:var(--muted);font-size:13px;text-decoration:none;word-break:break-all}}
.pill{{font-size:12px;font-weight:600;padding:3px 10px;border-radius:999px;white-space:nowrap}}
.pill.up{{background:rgba(46,160,67,.2);color:#56d364}} .pill.down{{background:rgba(229,83,75,.2);color:#ff7b72}}
.pill.unknown{{background:var(--none);color:var(--muted)}}
.bars{{display:flex;gap:2px;margin:14px 0 4px;height:30px}}
.b{{flex:1;border-radius:2px;background:var(--none)}} .b.up{{background:var(--up)}}
.b.down{{background:var(--down)}} .b.partial{{background:var(--part)}}
.legend{{display:flex;justify-content:space-between;color:var(--muted);font-size:11px}}
dl{{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:14px 0 0}}
dt{{color:var(--muted);font-size:11px;text-transform:uppercase;letter-spacing:.04em}} dd{{margin:0;font-weight:600}}
.err{{color:#ff7b72;font-size:13px;margin:8px 0 0}} .red{{color:#ff7b72}}
details{{margin-top:12px;font-size:13px;color:var(--muted)}} summary{{cursor:pointer}}
ul{{margin:6px 0 0;padding-left:18px}}
footer{{color:var(--muted);font-size:12px;text-align:center;margin-top:24px}}
footer a{{color:var(--muted)}}
@media (max-width:560px){{dl{{grid-template-columns:repeat(2,1fr)}}}}
</style></head>
<body><main>
<h1>{escape(title)}</h1>
<p class="sub">Checked every 5 minutes from AWS us-east-1 · updated {escape(generated_at)} UTC
· page refreshes every minute</p>
{banner}
{"".join(cards)}
<footer>Built with AWS Lambda, EventBridge, DynamoDB and SNS ·
<a href="https://github.com/naveen64221/cloudpulse">source</a> · <a href="api/status">JSON</a></footer>
</main></body></html>"""
