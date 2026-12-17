"""
All metrics are computed deterministically — no LLM involved.

Inputs: lists of PR dicts from the GitHub API (or cached snapshot).
"""
from __future__ import annotations

import statistics
from datetime import datetime, timedelta, timezone
from typing import NamedTuple


def _dt(s: str | None) -> datetime | None:
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _now() -> datetime:
    return datetime.now(timezone.utc)


class WeekMetrics(NamedTuple):
    prs_merged: int
    median_cycle_hours: float | None  # open → merge
    median_time_to_first_review_hours: float | None  # ready → first human review
    stale_prs: int           # open, no activity for 7+ days
    aging_open_bugs: int     # open issues labelled bug, older than 14 days
    throughput_trend: float  # ratio vs. 4-week average (1.0 = same, >1 = faster)
    reviewed_prs: int = 0    # merged PRs the first-review median is based on
    prs_with_review_data: int = 0  # merged PRs whose review history we have
    open_prs_cut_off: bool = False     # the open PR list is probably incomplete
    merged_prs_cut_off: bool = False   # the closed PR list stops inside the 4-week window

    @property
    def stale_text(self) -> str:
        return f"at least {self.stale_prs}" if self.open_prs_cut_off else str(self.stale_prs)

    @property
    def data_notes(self) -> list[str]:
        notes = []
        if self.open_prs_cut_off:
            notes.append(
                "The saved list of open PRs was probably cut off, and the least recently updated "
                "go first. Stale PR, bottleneck and reviewer figures may be too low."
            )
        if self.merged_prs_cut_off:
            notes.append(
                "The list of closed PRs stops inside the 4-week window, so merge counts and the "
                "throughput trend may be wrong."
            )
        return notes


def review_wait_hours(pr: dict, history: dict) -> float | None:
    """
    Hours from when a PR was ready for review to its first human review, or None.

    Ready means opened, or marked ready if the PR started as a draft. Reviews by
    bots or the author, and reviews before it was ready or after the merge, don't count.
    """
    ready = _dt(pr["created_at"])
    draft_events = sorted(history["draft_events"], key=lambda e: _dt(e["created_at"]))
    # If the first draft change is "ready", the PR must have started as a draft
    if draft_events and draft_events[0]["event"] == "ready_for_review":
        ready = _dt(draft_events[0]["created_at"])

    author = (pr.get("user") or {}).get("login")
    merged = _dt(pr.get("merged_at"))
    times = [
        submitted
        for r in history["reviews"]
        if (submitted := _dt(r.get("submitted_at")))  # pending reviews have no timestamp
        and r["user"]["type"] != "Bot"
        and (r["user"]["login"] is None or r["user"]["login"] != author)
        and submitted >= ready
        and (merged is None or submitted <= merged)
    ]
    return (min(times) - ready).total_seconds() / 3600 if times else None


def compute_metrics(
    prs: list[dict],
    issues: list[dict],
    days: int = 7,
    now: datetime | None = None,
    review_history: dict[str, dict] | None = None,
    open_prs_cut_off: bool = False,
    merged_prs_cut_off: bool = False,
) -> WeekMetrics:
    now = now or _now()
    cutoff = now - timedelta(days=days)
    four_week_cutoff = now - timedelta(weeks=4)

    # --- PRs merged this window ---
    merged_this_week = [
        p for p in prs
        if p.get("merged_at") and _dt(p["merged_at"]) >= cutoff
    ]

    # --- Cycle time: created_at → merged_at ---
    cycle_hours: list[float] = []
    for p in merged_this_week:
        created = _dt(p.get("created_at"))
        merged = _dt(p.get("merged_at"))
        if created and merged:
            cycle_hours.append((merged - created).total_seconds() / 3600)

    # --- Time to first review: real review timestamps only, never updated_at ---
    with_history = [p for p in merged_this_week if str(p["number"]) in (review_history or {})]
    waits = [review_wait_hours(p, review_history[str(p["number"])]) for p in with_history]
    review_hours = [w for w in waits if w is not None]

    # --- Stale open PRs ---
    stale_cutoff = now - timedelta(days=7)
    stale_prs = sum(
        1 for p in prs
        if p.get("state") == "open"
        and (_dt(p.get("updated_at")) or now) < stale_cutoff
    )

    # --- Aging open bugs ---
    bug_cutoff = now - timedelta(days=14)
    aging_bugs = sum(
        1 for i in issues
        if i.get("state") == "open"
        and any(l["name"].lower() in ("bug", "type: bug", "kind/bug") for l in i.get("labels", []))
        and (_dt(i.get("created_at")) or now) < bug_cutoff
    )

    # --- Throughput trend: merged this week vs. weekly average over last 4 weeks ---
    merged_4w = [
        p for p in prs
        if p.get("merged_at") and _dt(p["merged_at"]) >= four_week_cutoff
    ]
    weekly_avg_4w = len(merged_4w) / 4 if merged_4w else 0
    trend = (len(merged_this_week) / weekly_avg_4w) if weekly_avg_4w > 0 else 1.0

    return WeekMetrics(
        prs_merged=len(merged_this_week),
        median_cycle_hours=statistics.median(cycle_hours) if cycle_hours else None,
        median_time_to_first_review_hours=statistics.median(review_hours) if review_hours else None,
        stale_prs=stale_prs,
        aging_open_bugs=aging_bugs,
        throughput_trend=round(trend, 2),
        reviewed_prs=len(review_hours),
        prs_with_review_data=len(with_history),
        open_prs_cut_off=open_prs_cut_off,
        merged_prs_cut_off=merged_prs_cut_off,
    )
