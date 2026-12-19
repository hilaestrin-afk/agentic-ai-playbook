from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from tests.factories import make_pr, make_issue
from delivery_digest.metrics import compute_metrics, review_wait_hours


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


_NOW = datetime(2026, 12, 18, 12, tzinfo=timezone.utc)


def _merged(first_number: int, hours_ago: list[float]) -> list[dict]:
    return [
        make_pr(number=first_number + i, merged_at=_NOW - timedelta(hours=h))
        for i, h in enumerate(hours_ago)
    ]


def test_throughput_trend_above_average():
    # 8 merged in the last 7 days, 16 more in the 3 weeks before (8 + 16 = 24 in 4 weeks)
    this_week = _merged(200, [12 * i for i in range(1, 9)])           # 0.5 to 4 days ago
    earlier = _merged(100, [24 * (8 + i) for i in range(16)])         # 8 to 23 days ago
    m = compute_metrics(this_week + earlier, [], days=7, now=_NOW)
    # 8 per week vs. 24 / 4 = 6 per week → 1.33
    assert m.prs_merged == 8
    assert m.merged_per_week == pytest.approx(8.0)
    assert m.baseline_per_week == pytest.approx(6.0)
    assert m.throughput_trend == pytest.approx(1.33, abs=0.001)


@pytest.mark.parametrize("days", [7, 14, 21, 28])
def test_steady_pace_gives_a_flat_trend_for_any_window(days):
    """
    Regression: the trend compared an N-day count with a 7-day average, so a
    steady 10 PRs a week showed 2.0x for a 14-day window and 4.0x for 28 days.
    """
    # Exactly 10 merges in each of the last 4 weeks
    prs = _merged(1, [week * 168 + 168 * (i + 0.5) / 10 for week in range(4) for i in range(10)])
    m = compute_metrics(prs, [], days=days, now=_NOW)
    assert m.prs_merged == 10 * days // 7
    assert m.merged_per_week == pytest.approx(10.0)
    assert m.baseline_per_week == pytest.approx(10.0)
    assert m.throughput_trend == pytest.approx(1.0)


def test_trend_for_a_short_window_uses_its_daily_rate():
    # 3 merges in 3 days is 7 a week; 14 merges in 4 weeks is 3.5 a week
    recent = _merged(1, [10, 30, 50])
    older = _merged(100, [24 * (4 + 2 * i) for i in range(11)])  # 4 to 24 days ago
    m = compute_metrics(recent + older, [], days=3, now=_NOW)
    assert m.prs_merged == 3
    assert m.merged_per_week == pytest.approx(7.0)
    assert m.baseline_per_week == pytest.approx(3.5)
    assert m.throughput_trend == pytest.approx(2.0)


def test_week_with_no_merges_keeps_the_real_four_week_average():
    # Nothing merged in the last 7 days, 12 merged 8 to 26 days ago: the average is
    # 3 a week, not 0, and the trend is 0x
    older = _merged(100, [24 * (8 + 2 * i) for i in range(10)] + [24 * 26, 24 * 27])
    m = compute_metrics(older, [], days=7, now=_NOW)
    assert m.prs_merged == 0
    assert m.merged_per_week == 0.0
    assert m.baseline_per_week == pytest.approx(3.0)
    assert m.throughput_trend == 0.0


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
    corrupted = _merged(1, [10 * i for i in range(1, 9)])
    m_bad = compute_metrics(corrupted, [], days=7, now=_NOW)
    # 8 merged this week / (8 total / 4 weeks) = 4.0
    assert m_bad.throughput_trend == pytest.approx(4.0, abs=0.01)
    assert m_bad.prs_merged == 8

    # Correct snapshot: same 8 this week + 32 spread over the prior 3 weeks
    # (8 to about 27 days ago, all inside the 4-week window)
    prior = _merged(100, [24 * (8 + 0.6 * i) for i in range(32)])
    m_good = compute_metrics(corrupted + prior, [], days=7, now=_NOW)
    # 4-week total = 40 PRs → avg = 10/week; this week = 8 → trend 0.80
    assert m_good.prs_merged == 8
    assert m_good.throughput_trend == pytest.approx(0.80, abs=0.01)


def _review(login: str, submitted_at: datetime | None, user_type: str = "User") -> dict:
    return {
        "user": {"login": login, "type": user_type},
        "submitted_at": submitted_at.isoformat() if submitted_at else None,
    }


def _history(reviews=(), draft_events=()) -> dict:
    return {
        "reviews": list(reviews),
        "draft_events": [{"event": e, "created_at": t.isoformat()} for e, t in draft_events],
    }


_OPENED = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _at(hours: float) -> datetime:
    return _OPENED + timedelta(hours=hours)


def test_review_wait_ignores_bots_author_pending_and_post_merge_reviews():
    pr = make_pr(created_at=_OPENED, merged_at=_at(8), user_login="author")
    ignored = [
        _review("author", _at(1)),
        _review("ci-bot", _at(2), user_type="Bot"),
        _review("drafting", None),
        _review("late", _at(9)),
    ]
    # Out of order on purpose: the earliest must win, not the first listed
    real = [_review("second", _at(6)), _review("first", _at(5))]

    assert review_wait_hours(pr, _history(ignored + real)) == pytest.approx(5)
    assert review_wait_hours(pr, _history(ignored)) is None


def test_review_wait_starts_when_a_draft_is_marked_ready():
    pr = make_pr(created_at=_OPENED, merged_at=_at(20))
    reviews = [_review("early", _at(2)), _review("reviewer", _at(13))]
    history = _history(reviews, [("ready_for_review", _at(10))])
    assert review_wait_hours(pr, history) == pytest.approx(3)


def test_review_wait_starts_at_open_when_pr_became_a_draft_later():
    pr = make_pr(created_at=_OPENED, merged_at=_at(20))
    history = _history(
        [_review("reviewer", _at(2))],
        [("ready_for_review", _at(10)), ("convert_to_draft", _at(5))],
    )
    assert review_wait_hours(pr, history) == pytest.approx(2)


def test_time_to_first_review_median_counts_only_reviewed_prs():
    opened = _now() - timedelta(hours=10)
    prs = [make_pr(number=n, created_at=opened, merged_at=_now()) for n in (1, 2, 3, 4)]
    history = {
        "1": _history([_review("a", opened + timedelta(hours=2))]),
        "2": _history([_review("a", opened + timedelta(hours=4))]),
        "3": _history(),  # history known, no review; PR 4 has no history at all
    }
    m = compute_metrics(prs, [], days=7, review_history=history)
    assert m.median_time_to_first_review_hours == pytest.approx(3)
    assert (m.reviewed_prs, m.prs_with_review_data) == (2, 3)


def test_updated_at_never_stands_in_for_a_review():
    pr = make_pr(merged_at=_now(), updated_at=_now())
    m = compute_metrics([pr], [], days=7)
    assert m.median_time_to_first_review_hours is None
    assert m.prs_with_review_data == 0
