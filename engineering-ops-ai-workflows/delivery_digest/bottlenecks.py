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


class PendingReviewRequests(TypedDict):
    login: str
    pending_requests: int  # open PRs that list this person as a requested reviewer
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


def pending_review_requests(prs: list[dict]) -> list[PendingReviewRequests]:
    """
    Open PRs per person listed as a requested reviewer, busiest first.

    This is a rough sign of review load, not the load itself: it doesn't weigh
    PR size or complexity, and leaves out reviews nobody requested. GitHub also
    drops a person from the list once they submit a review.
    """
    requests: dict[str, PendingReviewRequests] = {}
    for p in prs:
        if p.get("state") != "open":
            continue
        for reviewer in p.get("requested_reviewers", []):
            login = reviewer.get("login", "unknown")
            if login not in requests:
                requests[login] = PendingReviewRequests(login=login, pending_requests=0, prs=[])
            requests[login]["pending_requests"] += 1
            requests[login]["prs"].append(p["number"])

    return sorted(requests.values(), key=lambda r: r["pending_requests"], reverse=True)
