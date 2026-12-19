"""
Generates a simple self-contained HTML page with 3 inline charts.
No LLM. Uses only the browser's built-in Canvas API via inline JS.
"""
from __future__ import annotations

import html
from urllib.parse import urlsplit

from .metrics import WeekMetrics
from .bottlenecks import PrBottleneck

_TEMPLATE = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Delivery Digest — {title}</title>
<style>
  body {{ font-family: system-ui, sans-serif; max-width: 900px; margin: 2rem auto; padding: 0 1rem; color: #111; }}
  h1 {{ font-size: 1.4rem; margin-bottom: 0.25rem; }}
  .meta {{ color: #666; font-size: 0.85rem; margin-bottom: 2rem; }}
  .charts {{ display: grid; grid-template-columns: 1fr 1fr; gap: 2rem; }}
  canvas {{ border: 1px solid #e5e7eb; border-radius: 6px; }}
  .narrative {{ background: #f9fafb; border-left: 4px solid #6366f1; padding: 1rem 1.25rem; margin: 2rem 0; border-radius: 4px; }}
  .narrative h2 {{ font-size: 1rem; margin: 0 0 0.5rem; }}
  .narrative p {{ margin: 0.4rem 0; font-size: 0.9rem; line-height: 1.5; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.85rem; margin-top: 1.5rem; }}
  th, td {{ text-align: left; padding: 0.5rem 0.75rem; border-bottom: 1px solid #e5e7eb; }}
  th {{ background: #f3f4f6; }}
  a {{ color: #4f46e5; }}
</style>
</head>
<body>
<h1>Weekly Delivery Digest — {repo}</h1>
<div class="meta">Generated {date} &middot; {days}-day window{window} &middot; Data: trufflesecurity/trufflehog (public GitHub)</div>
{data_notes}
<div class="narrative">
  <h2>Summary</h2>
  <p><strong>What moved:</strong> {what_moved}</p>
  <p><strong>At risk:</strong> {at_risk}</p>
  <p><strong>Needs decision:</strong> {needs_decision}</p>
</div>

<div class="charts">
  <div>
    <canvas id="throughputChart" width="380" height="240"></canvas>
  </div>
  <div>
    <canvas id="cycleChart" width="380" height="240"></canvas>
  </div>
  <div style="grid-column: 1 / -1;">
    <canvas id="bottleneckChart" width="780" height="200"></canvas>
  </div>
</div>

<table>
  <thead><tr><th>#</th><th>Bottleneck</th><th>Days open</th><th>Reason</th></tr></thead>
  <tbody>{bottleneck_rows}</tbody>
</table>

<script>
const metrics = {metrics_json};
const bottlenecks = {bottlenecks_json};

// Chart 1: Throughput bar (per-week merge rate: this window vs 4-week average)
(function() {{
  const c = document.getElementById('throughputChart');
  const ctx = c.getContext('2d');
  const thisWindow = metrics.merged_per_week;
  const avg = metrics.baseline_per_week;
  const bars = [['4-wk avg', avg, '#a5b4fc'], ['This window', thisWindow, '#6366f1']];
  const max = Math.max(...bars.map(b => b[1])) * 1.3 || 10;
  ctx.clearRect(0, 0, c.width, c.height);
  ctx.font = '12px system-ui';
  ctx.fillStyle = '#374151';
  ctx.fillText('PRs Merged per Week — This Window vs 4-Week Avg', 10, 20);
  bars.forEach(([label, val, color], i) => {{
    const x = 60 + i * 160;
    const barH = Math.round((val / max) * 150);
    const y = 190 - barH;
    ctx.fillStyle = color;
    ctx.fillRect(x, y, 100, barH);
    ctx.fillStyle = '#374151';
    ctx.fillText(label, x + 10, 210);
    ctx.fillText(String(val), x + 40, y - 5);
  }});
}})();

// Chart 2: Cycle time gauge
(function() {{
  const c = document.getElementById('cycleChart');
  const ctx = c.getContext('2d');
  const hours = metrics.median_cycle_hours;
  ctx.font = '12px system-ui';
  ctx.fillStyle = '#374151';
  ctx.fillText('Median PR Cycle Time (hours)', 10, 20);
  if (hours == null) {{
    ctx.fillText('No data', 150, 130);
    return;
  }}
  const cx = 190, cy = 140, r = 80;
  const pct = Math.min(hours / 168, 1);
  const color = hours < 24 ? '#22c55e' : hours < 72 ? '#f59e0b' : '#ef4444';
  ctx.beginPath(); ctx.arc(cx, cy, r, Math.PI, 2 * Math.PI); ctx.strokeStyle = '#e5e7eb'; ctx.lineWidth = 16; ctx.stroke();
  ctx.beginPath(); ctx.arc(cx, cy, r, Math.PI, Math.PI + pct * Math.PI); ctx.strokeStyle = color; ctx.lineWidth = 16; ctx.stroke();
  ctx.font = 'bold 22px system-ui'; ctx.fillStyle = color; ctx.textAlign = 'center';
  ctx.fillText(hours.toFixed(1) + 'h', cx, cy + 10);
  ctx.font = '11px system-ui'; ctx.fillStyle = '#6b7280';
  ctx.fillText('median cycle time', cx, cy + 28);
  ctx.textAlign = 'left';
}})();

// Chart 3: Bottleneck reasons bar
(function() {{
  const c = document.getElementById('bottleneckChart');
  const ctx = c.getContext('2d');
  ctx.font = '12px system-ui'; ctx.fillStyle = '#374151';
  ctx.fillText('Open PR Bottlenecks by Type', 10, 20);
  const counts = {{}};
  bottlenecks.forEach(b => {{ counts[b.reason] = (counts[b.reason] || 0) + 1; }});
  const entries = Object.entries(counts);
  const colors = {{ awaiting_review: '#6366f1', long_discussion: '#f59e0b', stale: '#94a3b8' }};
  const max = Math.max(...entries.map(e => e[1]), 1) * 1.3;
  entries.forEach(([reason, count], i) => {{
    const x = 50 + i * 180;
    const barH = Math.round((count / max) * 130);
    const y = 175 - barH;
    ctx.fillStyle = colors[reason] || '#94a3b8';
    ctx.fillRect(x, y, 120, barH);
    ctx.fillStyle = '#374151';
    ctx.fillText(reason.replace('_', ' '), x, 195);
    ctx.fillText(String(count), x + 50, y - 5);
  }});
  if (!entries.length) {{ ctx.fillText('No bottlenecks detected', 300, 100); }}
}})();
</script>
</body>
</html>
"""


def _escape_html(value: object) -> str:
    return html.escape(str(value), quote=True)


def _safe_href(value: object) -> str | None:
    if not isinstance(value, str) or any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        return None
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            return None
        parsed.port
    except ValueError:
        return None
    return _escape_html(value)


def _script_json(value: object) -> str:
    import json

    return (
        json.dumps(value)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def render_html(
    metrics: WeekMetrics,
    bottlenecks: list[PrBottleneck],
    narrative_what_moved: str,
    narrative_at_risk: str,
    narrative_needs_decision: str,
    repo: str,
    days: int,
    report_date: str,
    window: str | None = None,
) -> str:
    row_parts = []
    for bottleneck in bottlenecks[:20]:
        number = _escape_html(bottleneck["number"])
        href = _safe_href(bottleneck.get("url"))
        pr_number = f'<a href="{href}">#{number}</a>' if href else f"#{number}"
        row_parts.append(
            f"<tr><td>{pr_number}</td>"
            f"<td>{_escape_html(str(bottleneck['title'])[:80])}</td>"
            f"<td>{_escape_html(bottleneck['days_open'])}</td>"
            f"<td>{_escape_html(bottleneck['reason'])}</td></tr>"
        )
    rows = "".join(row_parts) or "<tr><td colspan='4'>No bottlenecks detected</td></tr>"

    metrics_dict = {
        "prs_merged": metrics.prs_merged,
        "median_cycle_hours": metrics.median_cycle_hours,
        "throughput_trend": metrics.throughput_trend,
        "merged_per_week": metrics.merged_per_week,
        "baseline_per_week": metrics.baseline_per_week,
        "stale_prs": metrics.stale_prs,
        "aging_open_bugs": metrics.aging_open_bugs,
    }

    return _TEMPLATE.format(
        title=_escape_html(f"{report_date} ({repo})"),
        repo=_escape_html(repo),
        date=_escape_html(report_date),
        days=days,
        window=_escape_html(f", {window}") if window else "",
        data_notes="".join(
            f"<p><strong>Incomplete data:</strong> {_escape_html(note)}</p>\n"
            for note in metrics.data_notes
        ),
        what_moved=_escape_html(narrative_what_moved),
        at_risk=_escape_html(narrative_at_risk),
        needs_decision=_escape_html(narrative_needs_decision),
        bottleneck_rows=rows,
        metrics_json=_script_json(metrics_dict),
        bottlenecks_json=_script_json(
            [{"reason": b["reason"]} for b in bottlenecks[:20]]
        ),
    )
