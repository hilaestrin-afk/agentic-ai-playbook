from __future__ import annotations

import re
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

    def fetch_pull_requests(*, offline, state, since=None, max_items=None):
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
    # The window names its hours and time zone, not just a date
    assert re.search(
        r"\*\*Window:\*\* 7 days, \d{4}-\d\d-\d\d \d\d:\d\d to \d{4}-\d\d-\d\d \d\d:\d\d UTC", markdown
    )
    assert "| PRs merged | 1 |" in markdown
    # 1 merged this week vs. 13 in 4 weeks (3.25 a week)
    assert (
        "| Throughput trend | 0.31× (1.0 PRs merged per week in this window "
        "vs. 3.2 per week over the last 4 weeks) |"
    ) in markdown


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


def _run_with_open_prs(tmp_path, monkeypatch, count: int, offline: bool) -> tuple[str, str]:
    old = datetime.now(timezone.utc) - timedelta(days=30)
    open_prs = [
        {**_pr(n, old), "state": "open", "merged_at": None, "requested_reviewers": []}
        for n in range(count)
    ]
    limits = {}

    def fetch_pull_requests(*, offline, state, since=None, max_items=None):
        limits[state] = max_items
        return open_prs if state == "open" else [_pr(9999, datetime.now(timezone.utc))]

    monkeypatch.setattr(cli, "snapshot_exists", lambda: offline)
    monkeypatch.setattr(cli, "fetch_pull_requests", fetch_pull_requests)
    monkeypatch.setattr(cli, "fetch_issues", lambda **kwargs: [])
    monkeypatch.setattr(cli, "fetch_review_history", lambda prs, offline: {})
    monkeypatch.setattr(cli, "DEMO_DIR", tmp_path)
    cli.run(days=7, dry_run=True, offline=offline)
    assert limits["open"] is None
    return tuple(next(tmp_path.glob(f"digest_*.{ext}")).read_text() for ext in ("md", "html"))


def test_live_digest_counts_every_open_pr(tmp_path, monkeypatch):
    markdown, html = _run_with_open_prs(tmp_path, monkeypatch, 300, offline=False)
    assert "| Stale open PRs (7+ days no activity) | 300 |" in markdown
    assert "Incomplete data" not in markdown + html


def test_digest_says_when_the_saved_open_pr_list_looks_cut_off(tmp_path, monkeypatch):
    markdown, html = _run_with_open_prs(tmp_path, monkeypatch, 200, offline=True)
    assert "| Stale open PRs (7+ days no activity) | at least 200 |" in markdown
    assert "Incomplete data" in markdown and "Incomplete data" in html


def test_closed_prs_are_cut_off_only_if_the_cap_hides_part_of_the_window():
    now = datetime.now(timezone.utc)
    recent = [_pr(n, now - timedelta(days=1)) for n in range(cli.MAX_CLOSED_PRS)]
    since = now - timedelta(days=28)
    assert cli._merged_prs_cut_off(recent, since)
    assert not cli._merged_prs_cut_off(recent[:-1], since)
    assert not cli._merged_prs_cut_off(recent[:-1] + [_pr(0, now - timedelta(days=40))], since)


def test_llm_is_told_when_counts_are_minimums():
    metrics = WeekMetrics(1, 2.0, None, 167, 0, 1.0)
    complete = _build_payload(metrics, [], [], [], 7, "2026-01-01")
    assert complete["metrics"]["stale_open_prs"] == 167 and "data_limits" not in complete

    cut_off = _build_payload(
        metrics._replace(open_prs_cut_off=True), [], [], [], 7, "2026-01-01"
    )
    assert cut_off["metrics"]["stale_open_prs"] == "at least 167"
    assert cut_off["data_limits"]


def test_titles_cannot_break_the_digest_tables_or_links(tmp_path, monkeypatch):
    merged = datetime.now(timezone.utc) - timedelta(days=1)
    tricky = {**_pr(1, merged), "title": "Fix [WIP] a | b *not bold* <br>\nnext"}
    stale = {
        **_pr(2, merged - timedelta(days=30)),
        "state": "open", "merged_at": None, "title": "Open | stale [draft]",
        "requested_reviewers": [], "draft": False,
    }
    monkeypatch.setattr(cli, "snapshot_exists", lambda: False)
    monkeypatch.setattr(
        cli, "fetch_pull_requests", lambda **kw: [tricky] if kw["state"] == "closed" else [stale]
    )
    monkeypatch.setattr(cli, "fetch_issues", lambda **kwargs: [])
    monkeypatch.setattr(cli, "fetch_review_history", lambda prs, offline: {})
    monkeypatch.setattr(cli, "DEMO_DIR", tmp_path)
    cli.run(days=7, dry_run=True)
    markdown = next(tmp_path.glob("digest_*.md")).read_text()

    assert (
        r"- [Fix \[WIP\] a \| b \*not bold\* \<br\> next]"
        "(https://github.com/example/repo/pull/1) (#1)"
    ) in markdown
    row = next(line for line in markdown.splitlines() if line.startswith("| [#2]"))
    assert r"Open \| stale \[draft\]" in row
    # Four cells: an escaped "|" doesn't start a new one
    assert len(row.replace(r"\|", "").strip("|").split("|")) == 4


def test_window_text_gives_hours_and_time_zone():
    start = datetime(2026, 12, 12, 23, 30, tzinfo=timezone(timedelta(hours=2)))
    end = datetime(2026, 12, 19, 21, 30, tzinfo=timezone.utc)
    # 23:30 in Tel Aviv on Dec 12 is 21:30 UTC, the same day
    assert cli.window_text(start, end) == "2026-12-12 21:30 to 2026-12-19 21:30 UTC"
