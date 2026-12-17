"""
Deterministic bottleneck detection — no LLM.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import TypedDict


def _dt(s: str | None) -> datetime | None:
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _now() -> datetime:
    return datetime.now(timezone.utc)


class PrBottleneck(TypedDict):
    number: int
    title: str
    url: str
    days_open: int
    days_since_last_activity: int  # separate from days_open; use this for "waiting" language
    reason: str  # "awaiting_review" | "long_discussion" | "stale"


class ReviewerLoad(TypedDict):
    login: str
    assigned_reviews: int
    prs: list[int]


def find_bottlenecks(
    prs: list[dict],
    review_wait_days: int = 2,
    long_discussion_comments: int = 15,
    stale_days: int = 7,
    now: datetime | None = None,
) -> list[PrBottleneck]:
    bottlenecks: list[PrBottleneck] = []
    now = now or _now()

    for p in prs:
        if p.get("state") != "open":
            continue
        created = _dt(p.get("created_at"))
        updated = _dt(p.get("updated_at"))
        days_open = int((now - created).days) if created else 0
        days_since_update = int((now - updated).days) if updated else 0

        # Awaiting review: has requested reviewers and no recent activity
        if p.get("requested_reviewers") and days_since_update >= review_wait_days:
            bottlenecks.append(PrBottleneck(
                number=p["number"],
                title=p["title"],
                url=p["html_url"],
                days_open=days_open,
                days_since_last_activity=days_since_update,
                reason="awaiting_review",
            ))
        elif p.get("comments", 0) >= long_discussion_comments:
            bottlenecks.append(PrBottleneck(
                number=p["number"],
                title=p["title"],
                url=p["html_url"],
                days_open=days_open,
                days_since_last_activity=days_since_update,
                reason="long_discussion",
            ))
        elif days_since_update >= stale_days:
            bottlenecks.append(PrBottleneck(
                number=p["number"],
                title=p["title"],
                url=p["html_url"],
                days_open=days_open,
                days_since_last_activity=days_since_update,
                reason="stale",
            ))

    return sorted(bottlenecks, key=lambda b: b["days_open"], reverse=True)


def reviewer_load(prs: list[dict]) -> list[ReviewerLoad]:
    load: dict[str, ReviewerLoad] = {}
    for p in prs:
        if p.get("state") != "open":
            continue
        for reviewer in p.get("requested_reviewers", []):
            login = reviewer.get("login", "unknown")
            if login not in load:
                load[login] = ReviewerLoad(login=login, assigned_reviews=0, prs=[])
            load[login]["assigned_reviews"] += 1
            load[login]["prs"].append(p["number"])

    return sorted(load.values(), key=lambda r: r["assigned_reviews"], reverse=True)
