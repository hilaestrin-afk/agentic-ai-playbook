from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tests.factories import make_issue
from feedback_triage.models import IssueClassification, IssueType, Severity, Theme
from feedback_triage.scorer import score_themes


def _now():
    return datetime.now(timezone.utc)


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


def test_higher_severity_scores_higher():
    themes = [
        _theme("t1", [1], users=5),
        _theme("t2", [2], users=5),
    ]
    classifications = [
        _cls(1, Severity.critical),
        _cls(2, Severity.low),
    ]
    issues = [
        make_issue(1, created_at=_now() - timedelta(days=5)),
        make_issue(2, created_at=_now() - timedelta(days=5)),
    ]
    scored = score_themes(themes, classifications, issues)
    assert scored[0].theme_id == "t1"
    assert scored[0].score > scored[1].score


def test_more_users_scores_higher():
    themes = [
        _theme("t1", [1], users=10),
        _theme("t2", [2], users=1),
    ]
    classifications = [_cls(1), _cls(2)]
    issues = [
        make_issue(1, created_at=_now() - timedelta(days=5)),
        make_issue(2, created_at=_now() - timedelta(days=5)),
    ]
    scored = score_themes(themes, classifications, issues)
    assert scored[0].theme_id == "t1"


def test_newer_issues_score_higher():
    themes = [
        _theme("t1", [1], users=3),
        _theme("t2", [2], users=3),
    ]
    classifications = [_cls(1), _cls(2)]
    issues = [
        make_issue(1, created_at=_now() - timedelta(days=1)),
        make_issue(2, created_at=_now() - timedelta(days=90)),
    ]
    scored = score_themes(themes, classifications, issues)
    assert scored[0].theme_id == "t1"


def test_empty_themes():
    assert score_themes([], [], []) == []


def test_scores_in_zero_one_range():
    themes = [_theme(f"t{i}", [i], users=i) for i in range(1, 6)]
    classifications = [_cls(i) for i in range(1, 6)]
    issues = [make_issue(i, created_at=_now() - timedelta(days=i * 10)) for i in range(1, 6)]
    scored = score_themes(themes, classifications, issues)
    for t in scored:
        assert 0.0 <= t.score <= 1.0
