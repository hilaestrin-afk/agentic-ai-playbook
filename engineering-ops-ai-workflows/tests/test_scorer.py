from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from tests.factories import make_issue
from feedback_triage.models import IssueClassification, IssueType, Severity, Theme
from feedback_triage.scorer import score_themes

NOW = datetime(2026, 12, 18, 12, tzinfo=timezone.utc)


def _cls(number, severity=Severity.medium):
    return IssueClassification(
        issue_number=number,
        issue_type=IssueType.bug,
        product_area="detectors",
        severity=severity,
        one_line_summary="test",
        confidence=0.9,
    )


def _theme(tid, numbers, users):
    return Theme(
        theme_id=tid,
        label="test theme",
        issue_numbers=numbers,
        unique_users=users,
        representative_summary="test",
        score=0.0,
    )


def _issues(ages_in_days: dict[int, float]) -> list[dict]:
    return [make_issue(n, created_at=NOW - timedelta(days=age)) for n, age in ages_in_days.items()]


def test_higher_severity_scores_higher():
    themes = [_theme("t1", [1], users=5), _theme("t2", [2], users=5)]
    classifications = [_cls(1, Severity.critical), _cls(2, Severity.low)]
    scored = score_themes(themes, classifications, _issues({1: 5, 2: 5}), now=NOW)
    # Same reach and age (recency 1 / (1 + 5/30) = 0.857); severity 1.0 vs 0.25
    assert [t.theme_id for t in scored] == ["t1", "t2"]
    assert scored[0].score == pytest.approx(0.8571, abs=0.0001)
    assert scored[1].score == pytest.approx(0.2143, abs=0.0001)


def test_more_users_scores_higher():
    themes = [_theme("t1", [1], users=10), _theme("t2", [2], users=1)]
    scored = score_themes(themes, [_cls(1), _cls(2)], _issues({1: 0, 2: 0}), now=NOW)
    # Reach 10/10 vs 1/10, medium severity 0.5, brand-new issues
    assert [t.theme_id for t in scored] == ["t1", "t2"]
    assert scored[0].score == pytest.approx(0.5)
    assert scored[1].score == pytest.approx(0.05)


def test_newer_issues_score_higher():
    themes = [_theme("t1", [1], users=3), _theme("t2", [2], users=3)]
    scored = score_themes(themes, [_cls(1), _cls(2)], _issues({1: 0, 2: 90}), now=NOW)
    # Recency 1 / (1 + 0/30) = 1 vs 1 / (1 + 90/30) = 0.25
    assert [t.theme_id for t in scored] == ["t1", "t2"]
    assert scored[0].score == pytest.approx(0.5)
    assert scored[1].score == pytest.approx(0.125)


def test_a_critical_issue_from_one_user_is_not_ranked_below_common_minor_ones():
    """
    Regression: the score multiplies reach by severity, so one critical report
    scored 0.01 against 0.25 for a cosmetic issue a hundred people reported.
    """
    themes = [_theme("cosmetic", [1], users=100), _theme("critical", [2], users=1)]
    classifications = [_cls(1, Severity.low), _cls(2, Severity.critical)]
    scored = score_themes(themes, classifications, _issues({1: 0, 2: 0}), now=NOW)

    assert [t.theme_id for t in scored] == ["critical", "cosmetic"]
    assert scored[0].escalated and scored[0].critical_issues == [2]
    assert not scored[1].escalated and scored[1].critical_issues == []
    # The scores themselves stay as the formula gives them
    assert scored[0].score == pytest.approx(0.01)
    assert scored[1].score == pytest.approx(0.25)


def test_escalated_themes_keep_score_order_among_themselves():
    themes = [
        _theme("minor", [1], users=50),
        _theme("critical_small", [2], users=1),
        _theme("critical_big", [3, 4], users=10),
    ]
    classifications = [_cls(1, Severity.low), _cls(2, Severity.critical),
                       _cls(3, Severity.critical), _cls(4, Severity.low)]
    scored = score_themes(themes, classifications, _issues({1: 0, 2: 0, 3: 0, 4: 0}), now=NOW)
    assert [t.theme_id for t in scored] == ["critical_big", "critical_small", "minor"]
    assert scored[0].critical_issues == [3]


def test_empty_themes():
    assert score_themes([], [], []) == []


def test_scores_in_zero_one_range():
    themes = [_theme(f"t{i}", [i], users=i) for i in range(1, 6)]
    classifications = [_cls(i) for i in range(1, 6)]
    scored = score_themes(themes, classifications, _issues({i: i * 10 for i in range(1, 6)}), now=NOW)
    for t in scored:
        assert 0.0 <= t.score <= 1.0
