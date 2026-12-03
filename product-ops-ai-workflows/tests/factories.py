from __future__ import annotations

from datetime import datetime, timedelta, timezone


def _now() -> datetime:
    return datetime.now(timezone.utc)


def make_issue(
    number: int = 1,
    title: str = "Test issue",
    body: str = "",
    state: str = "open",
    labels: list[str] | None = None,
    created_at: datetime | None = None,
    updated_at: datetime | None = None,
    user_login: str = "user1",
) -> dict:
    now = _now()
    return {
        "number": number,
        "title": title,
        "body": body or "",
        "state": state,
        "labels": [{"name": l} for l in (labels or [])],
        "created_at": (created_at or now).isoformat(),
        "updated_at": (updated_at or now).isoformat(),
        "html_url": f"https://github.com/trufflesecurity/trufflehog/issues/{number}",
        "user": {"login": user_login},
        "comments": 0,
    }


def make_pr(
    number: int = 1,
    title: str = "Test PR",
    body: str = "",
    state: str = "closed",
    labels: list[str] | None = None,
    created_at: datetime | None = None,
    merged_at: datetime | None = None,
    updated_at: datetime | None = None,
    user_login: str = "dev1",
    merged: bool = True,
) -> dict:
    now = _now()
    created = created_at or (now - timedelta(hours=4))
    merge_time = merged_at or now
    return {
        "number": number,
        "title": title,
        "body": body or "",
        "state": state,
        "labels": [{"name": l} for l in (labels or [])],
        "created_at": created.isoformat(),
        "updated_at": (updated_at or merge_time).isoformat(),
        "merged_at": merge_time.isoformat() if merged else None,
        "html_url": f"https://github.com/trufflesecurity/trufflehog/pull/{number}",
        "user": {"login": user_login},
        "requested_reviewers": [],
    }
