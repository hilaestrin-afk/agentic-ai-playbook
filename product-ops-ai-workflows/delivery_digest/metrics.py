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
    median_time_to_first_review_hours: float | None  # None if no review timestamps
    stale_prs: int           # open, no activity for 7+ days
    aging_open_bugs: int     # open issues labelled bug, older than 14 days
    throughput_trend: float  # ratio vs. 4-week average (1.0 = same, >1 = faster)
    reviewed_prs: int = 0    # merged PRs the first-review median is based on


def first_review_at(pr: dict, reviews: list[dict]) -> str | None:
    """
    When someone other than the author first submitted a review, or None.

    Skips bots, unsubmitted (pending) reviews and reviews left after the merge.
    """
    author = (pr.get("user") or {}).get("login")
    merged = _dt(pr.get("merged_at"))
    times = []
    for review in reviews:
        user = review.get("user") or {}
        login = user.get("login")
        submitted = review.get("submitted_at")
        if not submitted or user.get("type") == "Bot" or (login and login == author):
            continue
        if merged and _dt(submitted) > merged:
            continue
        times.append(submitted)
    return min(times, key=_dt, default=None)


def compute_metrics(
    prs: list[dict],
    issues: list[dict],
    days: int = 7,
    now: datetime | None = None,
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

    # --- Time to first review: created_at → first submitted review ---
    # delivery_digest.cli adds _first_review_at from the GitHub reviews API. PRs without
    # it are left out; no other timestamp (such as updated_at) stands in for a review.
    review_hours: list[float] = []
    for p in merged_this_week:
        created = _dt(p.get("created_at"))
        first_review = _dt(p.get("_first_review_at"))
        if created and first_review:
            review_hours.append((first_review - created).total_seconds() / 3600)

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
    )
