from __future__ import annotations

import json

import httpx

from common import github_client


def test_review_history_is_saved_and_skips_prs_that_fail(tmp_path, monkeypatch):
    def get_pages(path, params=None):
        if "/2/" in path:
            raise httpx.ConnectError("boom")
        if path.endswith("/reviews"):
            return [{
                "user": {"login": "rev", "type": "User", "id": 1},
                "state": "APPROVED",
                "submitted_at": "2026-01-01T02:00:00Z",
                "body": "not saved",
            }]
        return [
            {"event": "ready_for_review", "created_at": "2026-01-01T01:00:00Z"},
            {"event": "merged", "created_at": "2026-01-01T03:00:00Z"},
        ]

    monkeypatch.setattr(github_client, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(github_client, "_get_pages", get_pages)
    assert github_client.fetch_review_history([], offline=True) == {}

    live = github_client.fetch_review_history([{"number": 1}, {"number": 2}])

    assert live == {"1": {
        "reviews": [{
            "user": {"login": "rev", "type": "User"},
            "state": "APPROVED",
            "submitted_at": "2026-01-01T02:00:00Z",
        }],
        "draft_events": [{"event": "ready_for_review", "created_at": "2026-01-01T01:00:00Z"}],
    }}
    assert json.loads((tmp_path / "pr_reviews.json").read_text()) == live
    assert github_client.fetch_review_history([], offline=True) == live


def test_a_small_issue_limit_does_not_shrink_the_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(github_client, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(
        github_client, "_get_pages", lambda path, params=None: [{"number": n} for n in range(5)]
    )
    assert len(github_client.fetch_issues(max_items=2)) == 2
    assert len(github_client.fetch_issues(offline=True)) == 5


def test_every_open_pr_is_fetched_and_saved(tmp_path, monkeypatch):
    monkeypatch.setattr(github_client, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(
        github_client, "_get_pages", lambda path, params=None: [{"number": n} for n in range(650)]
    )
    assert len(github_client.fetch_pull_requests(state="open")) == 650
    assert len(github_client.fetch_pull_requests(state="open", offline=True)) == 650
