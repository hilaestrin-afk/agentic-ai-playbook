from __future__ import annotations

from tests.factories import make_issue
from feedback_triage.models import IssueClassification, IssueType, Severity
from feedback_triage.clusterer import cluster


def _cls(number, itype=IssueType.bug, area="detectors"):
    return IssueClassification(
        issue_number=number,
        issue_type=itype,
        product_area=area,
        severity=Severity.medium,
        one_line_summary="test issue",
        confidence=0.9,
    )


def test_groups_same_type_and_area():
    cls = [_cls(1), _cls(2), _cls(3)]
    issues = [make_issue(i) for i in [1, 2, 3]]
    themes = cluster(cls, issues)
    assert len(themes) == 1
    assert len(themes[0].issue_numbers) == 3


def test_separates_different_areas():
    cls = [
        _cls(1, area="detectors"),
        _cls(2, area="CI/CD integration"),
    ]
    issues = [make_issue(i) for i in [1, 2]]
    themes = cluster(cls, issues)
    assert len(themes) == 2


def test_needs_review_excluded():
    c = _cls(1)
    c.needs_review = True
    cls = [c, _cls(2)]
    issues = [make_issue(i) for i in [1, 2]]
    themes = cluster(cls, issues)
    # Only issue 2 should be clustered
    assert all(1 not in t.issue_numbers for t in themes)
    assert any(2 in t.issue_numbers for t in themes)


def test_unique_user_count():
    cls = [_cls(1), _cls(2), _cls(3)]
    issues = [
        make_issue(1, user_login="alice"),
        make_issue(2, user_login="alice"),  # same user
        make_issue(3, user_login="bob"),
    ]
    themes = cluster(cls, issues)
    assert themes[0].unique_users == 2


def test_empty_input():
    assert cluster([], []) == []
