from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from tests.factories import make_pr, make_issue
from delivery_digest.metrics import compute_metrics, first_review_at


def _now():
    return datetime.now(timezone.utc)


def test_prs_merged_count():
    prs = [
        make_pr(number=i, merged_at=_now() - timedelta(hours=i * 2))
        for i in range(1, 6)
    ]
    m = compute_metrics(prs, [], days=7)
    assert m.prs_merged == 5


def test_prs_merged_excludes_old():
    old = make_pr(number=99, merged_at=_now() - timedelta(days=10))
    recent = make_pr(number=1, merged_at=_now() - timedelta(hours=1))
    m = compute_metrics([old, recent], [], days=7)
    assert m.prs_merged == 1


def test_prs_merged_excludes_unmerged():
    unmerged = make_pr(number=1, merged=False, merged_at=None, state="open")
    unmerged["merged_at"] = None
    m = compute_metrics([unmerged], [], days=7)
    assert m.prs_merged == 0


def test_median_cycle_time():
    prs = [
        make_pr(
            number=i,
            created_at=_now() - timedelta(hours=10),
            merged_at=_now() - timedelta(hours=10 - h),
        )
        for i, h in enumerate([2, 4, 6], start=1)
    ]
    m = compute_metrics(prs, [], days=7)
    assert m.median_cycle_hours == pytest.approx(4.0, abs=0.1)


def test_stale_prs():
    stale = make_pr(number=1, state="open", updated_at=_now() - timedelta(days=10))
    stale["state"] = "open"
    stale["merged_at"] = None
    fresh = make_pr(number=2, state="open", updated_at=_now())
    fresh["state"] = "open"
    fresh["merged_at"] = None
    m = compute_metrics([stale, fresh], [], days=7)
    assert m.stale_prs == 1


def test_aging_open_bugs():
    bug = make_issue(number=1, labels=["bug"], created_at=_now() - timedelta(days=20))
    fresh_bug = make_issue(number=2, labels=["bug"], created_at=_now() - timedelta(days=5))
    not_bug = make_issue(number=3, labels=["enhancement"], created_at=_now() - timedelta(days=20))
    m = compute_metrics([], [bug, fresh_bug, not_bug], days=7)
    assert m.aging_open_bugs == 1


def test_throughput_trend_above_average():
    # 8 PRs merged in last week, only 4/week over last 4 weeks → trend ≈ 2.0
    old_prs = [
        make_pr(number=i, merged_at=_now() - timedelta(days=i * 5))
        for i in range(1, 9)  # 8 spread over ~40 days → 2/week avg... let's be precise
    ]
    # 4 PRs/week × 4 weeks = 16 merged in 4 weeks
    four_week_prs = [
        make_pr(number=100 + i, merged_at=_now() - timedelta(days=i))
        for i in range(1, 17)
    ]
    # 8 merged this week
    this_week_prs = [
        make_pr(number=200 + i, merged_at=_now() - timedelta(hours=i))
        for i in range(1, 9)
    ]
    m = compute_metrics(four_week_prs + this_week_prs, [], days=7)
    # 4-week avg = (16 + 8) / 4 = 6, this week = 8 → trend ≈ 1.33
    assert m.throughput_trend > 1.0


def test_no_prs_returns_safe_defaults():
    m = compute_metrics([], [], days=7)
    assert m.prs_merged == 0
    assert m.median_cycle_hours is None
    assert m.stale_prs == 0
    assert m.throughput_trend == 1.0


def test_throughput_stale_snapshot_regression():
    """
    Regression for the cache-corruption bug: when prs_closed.json was
    written after applying the --days filter, only the current week's
    PRs were cached. With N PRs all in the last 7 days:
      weekly_avg_4w = N/4,  trend = N / (N/4) = 4.0  (regardless of N)

    This test shows that exact scenario so the 4.00x in the original
    committed example is explained: it was generated from a corrupted
    7-day-only snapshot, not the true 4-week history.
    With the fix (cache before filtering), the trend reflects reality.
    """
    # Corrupted snapshot: only 8 PRs, all in the last 7 days
    corrupted = [
        make_pr(number=i, merged_at=_now() - timedelta(hours=i * 10))
        for i in range(1, 9)
    ]
    m_bad = compute_metrics(corrupted, [], days=7)
    # 8 merged this week / (8 total / 4 weeks) = 4.0
    assert m_bad.throughput_trend == pytest.approx(4.0, abs=0.01)
    assert m_bad.prs_merged == 8

    # Correct snapshot: same 8 this week + 32 spread over prior 3 weeks
    prior = [
        make_pr(number=100 + i, merged_at=_now() - timedelta(days=8 + i))
        for i in range(32)
    ]
    m_good = compute_metrics(corrupted + prior, [], days=7)
    # 4-week total = 40 PRs → avg = 10/week; this week = 8 → trend ≈ 0.80
    assert m_good.prs_merged == 8
    assert m_good.throughput_trend < 1.5  # well below the spurious 4.0


def _review(login: str, submitted_at: datetime | None, user_type: str = "User") -> dict:
    return {
        "user": {"login": login, "type": user_type},
        "submitted_at": submitted_at.isoformat() if submitted_at else None,
    }


def test_first_review_ignores_author_bots_pending_and_post_merge_reviews():
    opened = _now() - timedelta(hours=10)
    merged = opened + timedelta(hours=8)
    pr = make_pr(created_at=opened, merged_at=merged, user_login="author")
    first_real = opened + timedelta(hours=5)
    ignored = [
        _review("author", opened + timedelta(hours=1)),
        _review("ci-bot", opened + timedelta(hours=2), user_type="Bot"),
        _review("drafting", None),
        _review("late", merged + timedelta(hours=1)),
    ]
    # Out of order on purpose: the earliest must win, not the first listed
    real = [_review("second", opened + timedelta(hours=6)), _review("first", first_real)]

    assert first_review_at(pr, ignored + real) == first_real.isoformat()
    assert first_review_at(pr, ignored) is None


def test_time_to_first_review_uses_only_prs_with_a_real_review():
    opened = _now() - timedelta(hours=10)
    prs = [make_pr(number=n, created_at=opened, merged_at=_now()) for n in (1, 2, 3)]
    prs[0]["_first_review_at"] = (opened + timedelta(hours=2)).isoformat()
    prs[1]["_first_review_at"] = (opened + timedelta(hours=4)).isoformat()

    m = compute_metrics(prs, [], days=7)

    assert m.median_time_to_first_review_hours == pytest.approx(3.0)
    assert m.reviewed_prs == 2


def test_updated_at_never_stands_in_for_a_review():
    pr = make_pr(merged_at=_now(), updated_at=_now())
    m = compute_metrics([pr], [], days=7)
    assert m.median_time_to_first_review_hours is None
    assert m.reviewed_prs == 0
