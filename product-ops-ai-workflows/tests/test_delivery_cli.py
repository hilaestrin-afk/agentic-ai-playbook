from __future__ import annotations

from datetime import datetime, timedelta, timezone

from delivery_digest import cli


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
    monkeypatch.setattr(cli, "OUT_DIR", tmp_path)

    cli.run(days=7, dry_run=True)

    offline, history_since = fetched["closed"]
    assert offline is False
    assert history_since is not None
    assert datetime.now(timezone.utc) - history_since >= timedelta(
        days=27, hours=23, minutes=59
    )
    markdown = next(tmp_path.glob("digest_*.md")).read_text()
    assert "**Window:** last 7 days" in markdown
    assert "| PRs merged | 1 |" in markdown
    assert "| Throughput trend | 0.31× vs. 4-week avg |" in markdown
