from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from common.config import DEMO_BANNER, DEMO_DIR, GITHUB_REPO, PORTFOLIO_REPO_URL
from common.markdown import md_text
from common.github_client import (
    fetch_issues,
    fetch_pull_requests,
    fetch_review_history,
    latest_activity,
    snapshot_exists,
)
from .metrics import compute_metrics
from .bottlenecks import find_bottlenecks, pending_review_requests
from .narrative import write_narrative
from .charts import render_html

log = logging.getLogger(__name__)

OUT_DIR = Path(__file__).parent / "examples"
MAX_CLOSED_PRS = 500  # newest first; years of older PRs would only bloat the snapshot


def _open_prs_cut_off(prs_open: list[dict], offline: bool) -> bool:
    """
    Live runs fetch every open PR. Older snapshots kept only the first 200, and a
    saved list doesn't say whether it is complete, so treat a round number as a sign.
    """
    return offline and bool(prs_open) and len(prs_open) % 100 == 0


def _merged_prs_cut_off(prs_closed: list[dict], since: datetime) -> bool:
    """True if the cap was reached before getting back to the start of the window."""
    if len(prs_closed) < MAX_CLOSED_PRS:
        return False
    oldest = min(datetime.fromisoformat(p["updated_at"].replace("Z", "+00:00")) for p in prs_closed)
    return oldest > since


def window_text(start: datetime, end: datetime) -> str:
    """
    The report window with its hours and time zone, e.g. "2026-12-12 16:05 to
    2026-12-19 16:05 UTC". A bare date would leave the reader guessing whether
    the window ends at the start of that day, at its end, or at some hour in
    between, and in whose time zone.
    """
    start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    return f"{start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M} UTC"


def _first_review_row(m) -> str:
    label = "Median time to first review"
    if not m.prs_with_review_data:
        return f"| {label} | unavailable (no review data) |"
    if m.median_time_to_first_review_hours is None:
        return f"| {label} | n/a (no qualifying reviews) |"
    return (
        f"| {label} ({m.reviewed_prs} of {m.prs_merged} merged PRs) "
        f"| {m.median_time_to_first_review_hours:.1f} h |"
    )


def run(days: int = 7, dry_run: bool = False, offline: bool = False, refresh: bool = False) -> None:
    if not refresh and not offline and snapshot_exists():
        log.info("Snapshot found — using cached data (pass --refresh to fetch live)")
        offline = True
    now = datetime.now(timezone.utc)
    history_since = now - timedelta(days=max(days, 28))

    log.info("Fetching PR data (days=%d, offline=%s)…", days, offline)
    prs_closed = fetch_pull_requests(
        offline=offline, state="closed", since=history_since, max_items=MAX_CLOSED_PRS
    )
    prs_open = fetch_pull_requests(offline=offline, state="open")
    all_prs = prs_closed + prs_open

    log.info("Fetching issue data…")
    issues = fetch_issues(offline=offline, state="open")

    if offline:
        now = latest_activity(all_prs, issues)
        log.info("Saved snapshot: reporting as of %s", now.date())
    report_since = now - timedelta(days=days)
    report_date = now.strftime("%Y-%m-%d")
    report_window = window_text(report_since, now)

    merged_this_week = [
        p for p in prs_closed
        if p.get("merged_at") and
        datetime.fromisoformat(p["merged_at"].replace("Z", "+00:00")) >= report_since
    ]
    review_history = fetch_review_history(merged_this_week, offline=offline)

    log.info("Computing metrics…")
    m = compute_metrics(
        all_prs,
        issues,
        days=days,
        now=now,
        review_history=review_history,
        open_prs_cut_off=_open_prs_cut_off(prs_open, offline),
        merged_prs_cut_off=_merged_prs_cut_off(prs_closed, now - timedelta(days=max(days, 28))),
    )
    for note in m.data_notes:
        log.warning("Incomplete data: %s", note)
    log.info(
        "PRs merged: %d | median cycle: %s h | stale: %d | trend: %.2f×",
        m.prs_merged,
        f"{m.median_cycle_hours:.1f}" if m.median_cycle_hours else "n/a",
        m.stale_prs,
        m.throughput_trend,
    )

    bottlenecks = find_bottlenecks(prs_open, now=now)
    loads = pending_review_requests(prs_open)

    log.info("Writing narrative (dry_run=%s)…", dry_run)
    narrative = write_narrative(
        metrics=m,
        bottlenecks=bottlenecks,
        review_requests=loads,
        merged_prs=merged_this_week,
        days=days,
        report_date=report_date,
        dry_run=dry_run,
    )

    out_dir = DEMO_DIR if dry_run else OUT_DIR
    md_path = out_dir / f"digest_{report_date}.md"
    html_path = out_dir / f"digest_{report_date}.html"

    _write_markdown(
        md_path, m, bottlenecks, loads, narrative, merged_this_week, days, report_date, dry_run,
        window=report_window,
    )
    _write_html(html_path, m, bottlenecks, narrative, days, report_date, window=report_window)

    log.info("Output written to:\n  %s\n  %s", md_path, html_path)


def _write_markdown(
    path: Path,
    m,
    bottlenecks,
    loads,
    narrative,
    merged_prs,
    days,
    report_date,
    dry_run=False,
    window: str | None = None,
) -> None:
    trend_str = (
        f"{m.throughput_trend:.2f}× ({m.merged_per_week:.1f} PRs merged per week in this window "
        f"vs. {m.baseline_per_week:.1f} per week over the last 4 weeks)"
    )
    cycle_str = f"{m.median_cycle_hours:.1f} h" if m.median_cycle_hours else "n/a"

    needs_review_banner = (
        "\n> **NEEDS REVIEW:** Narrative flagged — contains numbers not found in "
        "source data. Verify before distributing.\n"
        if narrative.needs_review else ""
    )
    lines = [
        f"# Weekly Delivery Digest — {report_date}",
        f"\n> **Data source:** trufflesecurity/trufflehog (public GitHub)  ",
        f"> **Window:** {days} days, {window}  " if window else f"> **Window:** {days} days to {report_date}  ",
        f"> **Generated by:** [engineering-ops-ai-workflows]({PORTFOLIO_REPO_URL}) (portfolio project)",
        needs_review_banner,
        *([DEMO_BANNER] if dry_run else []),
        *(f"> **Incomplete data:** {note}\n" for note in m.data_notes),
        "## Summary\n",
        f"**{narrative.one_line_summary}**\n",
        f"**What moved:** {narrative.what_moved}\n",
        f"**At risk:** {narrative.at_risk}\n",
        f"**Needs decision:** {narrative.needs_decision}\n",
        "## Metrics\n",
        f"| Metric | Value |",
        f"|--------|-------|",
        f"| PRs merged | {m.prs_merged} |",
        f"| Median cycle time | {cycle_str} |",
        _first_review_row(m),
        f"| Stale open PRs (7+ days no activity) | {m.stale_text} |",
        f"| Aging open bugs (14+ days) | {m.aging_open_bugs} |",
        f"| Throughput trend | {trend_str} |\n",
        f"## PRs Merged in the Last {days} Days\n",
    ]

    for p in merged_prs[:30]:
        lines.append(f"- [{md_text(p['title'])}]({p['html_url']}) (#{p['number']})")

    if not merged_prs:
        lines.append("_No PRs merged in this window._")

    lines += [
        "\n## Bottlenecks\n",
    ]

    if bottlenecks:
        lines.append("| PR | Title | Days open | Reason |")
        lines.append("|-----|-------|-----------|--------|")
        for b in bottlenecks[:15]:
            lines.append(f"| [#{b['number']}]({b['url']}) | {md_text(b['title'][:60])} | {b['days_open']} | {b['reason']} |")
    else:
        lines.append("_No bottlenecks detected._")

    if loads:
        lines += [
            "\n## Pending Review Requests\n",
            "_Open PRs where GitHub lists the person as a requested reviewer. A rough sign of "
            "review load: it doesn't weigh PR size or complexity, and leaves out reviews nobody "
            "requested._\n",
            "| Reviewer | Open PRs awaiting their review | PRs |",
            "|----------|--------------------------------|-----|",
        ]
        for r in loads[:10]:
            prs_str = ", ".join(f"#{n}" for n in r["prs"][:5])
            lines.append(f"| @{r['login']} | {r['pending_requests']} | {prs_str} |")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    log.info("Markdown digest → %s", path)


def _write_html(path, m, bottlenecks, narrative, days, report_date, window: str | None = None) -> None:
    html = render_html(
        metrics=m,
        bottlenecks=bottlenecks,
        narrative_what_moved=narrative.what_moved,
        narrative_at_risk=narrative.at_risk,
        narrative_needs_decision=narrative.needs_decision,
        repo=GITHUB_REPO,
        days=days,
        report_date=report_date,
        window=window,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html)
    log.info("HTML digest → %s", path)
