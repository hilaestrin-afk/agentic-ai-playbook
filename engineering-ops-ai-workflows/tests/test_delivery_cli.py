from __future__ import annotations

from datetime import datetime, timedelta, timezone

from delivery_digest import cli
from delivery_digest.metrics import WeekMetrics
from delivery_digest.narrative import _build_payload


def _pr(number: int, merged_at: datetime) -> dict:
    return {
        "number": number,
        "title": f"PR {number}",
        "html_url": f"https://github.com/example/repo/pull/{number}",
        "state": "closed",
        "created_at": (merged_at - timedelta(hours=2)).isoformat(),
        "updated_at": merged_at.isoformat(),
        "merged_at": merged_at.isoformat(),
    }


def test_live_fetch_includes_four_week_baseline_but_report_stays_seven_days(
    tmp_path, monkeypatch
):
    now = datetime.now(timezone.utc)
    closed_prs = [_pr(1, now - timedelta(days=1))]
    closed_prs.extend(
        _pr(number + 1, now - timedelta(days=8 + number))
        for number in range(12)
    )
    fetched = {}

    def fetch_pull_requests(*, offline, state, since=None, max_items):
        fetched[state] = (offline, since)
        if state == "open":
            return []
        assert since is not None
        return [
            pr for pr in closed_prs
            if datetime.fromisoformat(pr["updated_at"]) >= since
        ][:max_items]

    monkeypatch.setattr(cli, "snapshot_exists", lambda: False)
    monkeypatch.setattr(cli, "fetch_pull_requests", fetch_pull_requests)
    monkeypatch.setattr(cli, "fetch_issues", lambda **kwargs: [])
    monkeypatch.setattr(cli, "fetch_review_history", lambda prs, offline: {})
    monkeypatch.setattr(cli, "DEMO_DIR", tmp_path)

    cli.run(days=7, dry_run=True)

    offline, history_since = fetched["closed"]
    assert offline is False
    assert history_since is not None
    assert datetime.now(timezone.utc) - history_since >= timedelta(
        days=27, hours=23, minutes=59
    )
    markdown = next(tmp_path.glob("digest_*.md")).read_text()
    assert "**Window:** 7 days to" in markdown
    assert "| PRs merged | 1 |" in markdown
    assert "| Throughput trend | 0.31× vs. 4-week avg |" in markdown


def _run_with_history(tmp_path, monkeypatch, history: dict) -> str:
    merged = datetime.now(timezone.utc) - timedelta(days=1)
    closed = [_pr(number, merged) for number in (1, 2)]  # opened 2 h before the merge
    monkeypatch.setattr(cli, "snapshot_exists", lambda: False)
    monkeypatch.setattr(
        cli, "fetch_pull_requests", lambda **kw: closed if kw["state"] == "closed" else []
    )
    monkeypatch.setattr(cli, "fetch_issues", lambda **kwargs: [])
    monkeypatch.setattr(cli, "fetch_review_history", lambda prs, offline: history)
    monkeypatch.setattr(cli, "DEMO_DIR", tmp_path)
    cli.run(days=7, dry_run=True)
    return next(tmp_path.glob("digest_*.md")).read_text()


def test_digest_shows_time_to_first_review_and_its_coverage(tmp_path, monkeypatch):
    submitted = (datetime.now(timezone.utc) - timedelta(days=1, hours=1)).isoformat()
    review = {"user": {"login": "reviewer", "type": "User"}, "submitted_at": submitted}
    markdown = _run_with_history(
        tmp_path, monkeypatch, {"1": {"reviews": [review], "draft_events": []}}
    )
    assert "| Median time to first review (1 of 2 merged PRs) | 1.0 h |" in markdown


def test_digest_says_unavailable_without_review_data(tmp_path, monkeypatch):
    markdown = _run_with_history(tmp_path, monkeypatch, {})
    assert "| Median time to first review | unavailable (no review data) |" in markdown


def test_digest_separates_no_reviews_from_no_data(tmp_path, monkeypatch):
    markdown = _run_with_history(
        tmp_path, monkeypatch, {"1": {"reviews": [], "draft_events": []}}
    )
    assert "| Median time to first review | n/a (no qualifying reviews) |" in markdown


def test_llm_payload_mentions_first_review_only_when_measured():
    metrics = WeekMetrics(1, 2.0, None, 0, 0, 1.0)
    without = _build_payload(metrics, [], [], [], 7, "2026-01-01")["metrics"]
    assert not [key for key in without if "review" in key]

    metrics = metrics._replace(median_time_to_first_review_hours=1.5, reviewed_prs=1)
    measured = _build_payload(metrics, [], [], [], 7, "2026-01-01")["metrics"]
    assert measured["median_time_to_first_review_hours"] == 1.5
    assert measured["prs_in_first_review_median"] == 1
