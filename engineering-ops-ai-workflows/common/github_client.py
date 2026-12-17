"""
GitHub REST API client with local JSON caching.

All fetched pages are written to SNAPSHOT_DIR so reruns are fast and
--offline mode works without any network access or API key.
"""
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

from .config import GITHUB_TOKEN, GITHUB_REPO, SNAPSHOT_DIR

log = logging.getLogger(__name__)

_BASE = "https://api.github.com"
# GitHub's docs and API use both spellings for a PR going back to draft
DRAFT_EVENTS = ("ready_for_review", "convert_to_draft", "converted_to_draft")
_HEADERS = {
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}
if GITHUB_TOKEN:
    _HEADERS["Authorization"] = f"Bearer {GITHUB_TOKEN}"


def _cache_path(name: str) -> Path:
    return SNAPSHOT_DIR / f"{name}.json"


def _load_cache(name: str) -> list[dict] | None:
    p = _cache_path(name)
    if p.exists():
        return json.loads(p.read_text())
    return None


def _save_cache(name: str, data: list[dict]) -> None:
    _cache_path(name).write_text(json.dumps(data, indent=2, default=str))
    log.info("Cached %d items → %s", len(data), _cache_path(name))


def _get_pages(path: str, params: dict | None = None) -> list[dict]:
    items: list[dict] = []
    url = f"{_BASE}{path}"
    p = dict(params or {}, per_page=100)
    with httpx.Client(headers=_HEADERS, timeout=30) as client:
        while url:
            resp = client.get(url, params=p if "?" not in url else None)
            if resp.status_code == 403:
                reset = int(resp.headers.get("X-RateLimit-Reset", time.time() + 60))
                wait = max(reset - time.time(), 1)
                log.warning("Rate limited — sleeping %.0fs", wait)
                time.sleep(wait)
                resp = client.get(url, params=p if "?" not in url else None)
            resp.raise_for_status()
            batch = resp.json()
            if isinstance(batch, list):
                items.extend(batch)
            else:
                items.append(batch)
            p = {}
            url = _next_link(resp.headers.get("Link", ""))
    return items


def _next_link(link_header: str) -> str:
    for part in link_header.split(","):
        if 'rel="next"' in part:
            return part.split(";")[0].strip().strip("<>")
    return ""


def fetch_issues(
    offline: bool = False,
    since: datetime | None = None,
    state: str = "open",
    max_items: int | None = None,
) -> list[dict]:
    cache_key = f"issues_{state}"
    if offline:
        cached = _load_cache(cache_key)
        if cached is None:
            raise FileNotFoundError(f"No cached data at {_cache_path(cache_key)} — run without --offline first")
        return cached

    owner, repo = GITHUB_REPO.split("/")
    params: dict[str, Any] = {"state": state, "sort": "updated", "direction": "desc"}
    if since:
        params["since"] = since.isoformat()

    log.info("Fetching issues for %s/%s (state=%s)…", owner, repo, state)
    items = _get_pages(f"/repos/{owner}/{repo}/issues", params)
    # GitHub issues endpoint returns PRs too; keep only real issues
    issues = [i for i in items if "pull_request" not in i]
    # Save them all: a smaller max_items must not shrink the snapshot other tools read
    _save_cache(cache_key, issues)
    return issues[:max_items]


def fetch_pull_requests(
    offline: bool = False,
    state: str = "closed",
    since: datetime | None = None,
    max_items: int | None = None,
) -> list[dict]:
    cache_key = f"prs_{state}"
    if offline:
        cached = _load_cache(cache_key)
        if cached is None:
            raise FileNotFoundError(f"No cached data at {_cache_path(cache_key)}")
        return cached

    owner, repo = GITHUB_REPO.split("/")
    params: dict[str, Any] = {"state": state, "sort": "updated", "direction": "desc"}
    log.info("Fetching PRs for %s/%s (state=%s)…", owner, repo, state)
    items = _get_pages(f"/repos/{owner}/{repo}/pulls", params)
    # Cache the full paginated set before filtering, so reruns with different
    # time windows don't corrupt the snapshot with a narrower slice.
    _save_cache(cache_key, items[:max_items])
    if since:
        items = [p for p in items if _parse_dt(p.get("updated_at")) >= since]
    return items[:max_items]


def fetch_releases(offline: bool = False) -> list[dict]:
    cache_key = "releases"
    if offline:
        cached = _load_cache(cache_key)
        if cached is None:
            raise FileNotFoundError(f"No cached data at {_cache_path(cache_key)}")
        return cached

    owner, repo = GITHUB_REPO.split("/")
    log.info("Fetching releases for %s/%s…", owner, repo)
    items = _get_pages(f"/repos/{owner}/{repo}/releases")
    _save_cache(cache_key, items)
    return items


def fetch_issue_comments(issue_number: int, offline: bool = False) -> list[dict]:
    cache_key = f"comments_{issue_number}"
    if offline:
        cached = _load_cache(cache_key)
        return cached or []

    owner, repo = GITHUB_REPO.split("/")
    items = _get_pages(f"/repos/{owner}/{repo}/issues/{issue_number}/comments")
    _save_cache(cache_key, items)
    return items


def fetch_review_history(prs: list[dict], offline: bool = False) -> dict[str, dict]:
    """
    Real review history per PR number: submitted reviews and draft/ready changes.

    A PR is missing from the result when its history isn't saved or can't be
    fetched, which is different from having history with no reviews in it.
    """
    path = _cache_path("pr_reviews")
    saved: dict[str, dict] = json.loads(path.read_text()) if path.exists() else {}
    if offline:
        return saved

    owner, repo = GITHUB_REPO.split("/")
    fetched: dict[str, dict] = {}
    for pr in prs:
        number = pr["number"]
        try:
            reviews = _get_pages(f"/repos/{owner}/{repo}/pulls/{number}/reviews")
            events = _get_pages(f"/repos/{owner}/{repo}/issues/{number}/events")
        except httpx.HTTPError as exc:
            log.warning("No review history for #%d: %s", number, exc)
            continue
        fetched[str(number)] = {
            "reviews": [
                {
                    "user": {k: (r.get("user") or {}).get(k) for k in ("login", "type")},
                    "state": r.get("state"),
                    "submitted_at": r.get("submitted_at"),
                }
                for r in reviews
            ],
            "draft_events": [
                {"event": e["event"], "created_at": e["created_at"]}
                for e in events
                if e.get("event") in DRAFT_EVENTS
            ],
        }
    path.write_text(json.dumps({**saved, **fetched}, indent=2))
    log.info("Cached review history for %d PRs → %s", len(fetched), path)
    return fetched


def fetch_snapshot_reviews(days: int = 7) -> None:
    """Add review history for PRs merged in the last `days` days of the saved snapshot."""
    closed = fetch_pull_requests(offline=True, state="closed")
    now = latest_activity(
        closed, fetch_pull_requests(offline=True, state="open"), fetch_issues(offline=True)
    )
    cutoff = now - timedelta(days=days)
    fetch_review_history(
        [p for p in closed if p.get("merged_at") and _parse_dt(p["merged_at"]) >= cutoff]
    )


def _parse_dt(s: str | None) -> datetime:
    if not s:
        return datetime.min.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def latest_activity(*item_lists: list[dict]) -> datetime:
    """
    Newest updated_at across the given items, or the current time if there are none.

    Offline runs use this as "now", so a saved snapshot gives the same results
    whenever it is run instead of looking emptier as it ages.
    """
    times = [_parse_dt(i["updated_at"]) for items in item_lists for i in items if i.get("updated_at")]
    return max(times, default=datetime.now(timezone.utc))


def snapshot_exists() -> bool:
    """True if the core snapshot files are all present."""
    return all(
        (SNAPSHOT_DIR / f"{name}.json").exists()
        for name in ("issues_open", "prs_closed", "prs_open")
    )


def fetch_snapshot(days: int = 90) -> None:
    """Pull and cache all data needed by all three tools."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    log.info("Fetching full snapshot (last %d days)…", days)
    fetch_issues(state="open")
    fetch_issues(state="closed", since=since)
    fetch_pull_requests(state="closed", since=since)
    fetch_pull_requests(state="open")
    fetch_releases()
    fetch_snapshot_reviews()
    log.info("Snapshot complete → %s", SNAPSHOT_DIR)


if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch-snapshot", action="store_true")
    ap.add_argument(
        "--fetch-reviews",
        action="store_true",
        help="Only add review history for the saved snapshot's last 7 days; leaves other data as is",
    )
    ap.add_argument("--days", type=int, default=90)
    args = ap.parse_args()
    if args.fetch_snapshot:
        fetch_snapshot(args.days)
    elif args.fetch_reviews:
        fetch_snapshot_reviews()
